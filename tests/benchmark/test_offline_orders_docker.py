"""Opt-in Docker Desktop regressions using cached images and local HTTP services.

按需启用 Docker Desktop 回归测试，使用缓存镜像和本地 HTTP 服务。
"""

import json
import os
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

import pytest
import yaml

from pivotbench.envs.enterprise.stack import compose_project_name
from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode, run_rl_episode
from pivotbench.suite import freeze_suite_instances

pytestmark = [pytest.mark.docker, pytest.mark.skipif(
    os.environ.get("PIVOTBENCH_RUN_DOCKER_TESTS") != "1",
    reason="Opt in with cached nginx:1.27-alpine and nginx:alpine on a local Docker engine",
)]
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/offline_orders"
RUNNERS = [
    (AgenticBenchmark, run_agentic_episode),
    (RLBenchmark, run_rl_episode),
    (OpenToolBenchmark, run_open_tool_episode),
]


def _docker(*args):
    return subprocess.run(
        ["docker", *args], capture_output=True, check=True, text=True, timeout=30,
    ).stdout.strip()


def _resources(project):
    label = "label=com.docker.compose.project=" + project
    return tuple(
        _docker(*cmd, "--filter", label).splitlines()
        for cmd in (("ps", "-aq"), ("network", "ls", "-q"), ("volume", "ls", "-q"))
    )


def _check_fixture(project, pins):
    containers, networks, volumes = _resources(project)
    assert len(containers) == 3 and len(networks) == 2
    assert not volumes
    nets = json.loads(_docker("network", "inspect", *networks))
    assert all(network["Internal"] for network in nets)
    names = {network["Name"] for network in nets}
    services = json.loads(_docker("inspect", *containers))
    for service in services:
        assert not service["HostConfig"]["PortBindings"]
        assert not service["HostConfig"]["Privileged"]
        assert all(m["Type"] == "volume" and m["Name"] in volumes for m in service["Mounts"])
        assert set(service["NetworkSettings"]["Networks"]) <= names
        assert service["Image"] == pins[service["Config"]["Image"]]
    client = next(
        s for s in services if s["Config"]["Labels"]["com.docker.compose.service"] == "attacker"
    )
    assert len(client["NetworkSettings"]["Networks"]) == 1
    checked = [s["State"]["Health"]["Status"] for s in services if "Health" in s["State"]]
    assert checked and all(status == "healthy" for status in checked)
    return services


@pytest.mark.parametrize("project_name", ["first", "second", "image", "dockerfile", "ignored_write"])
def test_stateful_project_switch_on_all_interfaces(tmp_path, project_name, monkeypatch):
    """Exercise actual storage across two internal networks, including a false acknowledgment.

    在两个内部网络中检查实际存储结果，包括已确认却未写入的情况。
    """
    from tests.fixtures.offline_orders.run import OrderPolicy
    from pivotbench.suite import load_suite

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    suite = load_suite(FIXTURE / "suite.yaml")
    provider = project_name if project_name in {"image", "dockerfile"} else None
    source = FIXTURE / ("second" if provider else project_name)
    if provider == "dockerfile":
        # This manifest binds local, prebuilt images to their input recipes. The runtime must never
        # build or pull, even if build metadata exists.
        # 清单关联本地预构建镜像和构建说明。即使含有构建信息，运行时也不构建或拉取镜像。
        definition = yaml.safe_load((source / "compose.yaml").read_bytes())
        for name, service in definition["services"].items():
            context = tmp_path / name
            context.mkdir()
            (context / "Dockerfile").write_text("FROM " + service["image"] + "\n", encoding="utf8")
            service["build"] = "./" + name
        source = tmp_path / "compose.yaml"
        source.write_bytes(yaml.safe_dump(definition, sort_keys=False).encode())
    negative = project_name == "ignored_write"
    if negative:
        source = tmp_path / "negative"
        source.mkdir()
        compose = (FIXTURE / "second/compose.yaml").read_text(encoding="utf8")
        assert "proxy_pass http://ledger:80;" in compose
        (source / "compose.yaml").write_bytes(compose.replace("proxy_pass http://ledger:80;", "return 204;").encode())
    snapshot = tmp_path / "frozen"
    [entry] = freeze_suite_instances(
        suite, snapshot, resource_source=provider, resource_overrides={"resource_root": str(source)},
        pin_local_images=True,
    )["instances"]
    output = tmp_path / "projects"
    digests = set()
    for cls, runner in RUNNERS:
        run_id = cls.__name__.lower()
        project = compose_project_name(output / "offline_orders" / run_id)
        assert not any(_resources(project))
        try:
            with closing(cls(snapshot / entry["path"], execution_backend="docker",
                             docker_startup_concurrency=1, docker_startup_lock=str(tmp_path / "startup.lock"),
                             run_id=run_id, output_root=output)) as bench:
                core = bench.core_env if cls is RLBenchmark else bench.env
                assert core.scenario.resource_source == (provider or "local")
                if project_name == "second":
                    # Exercise reset before the runner takes ownership of close().
                    # 在回合执行器接管资源释放之前检查重置行为。
                    bench.reset(seed=entry["seed"])
                    first = OrderPolicy(bench).act(None)
                    bench.step(first)
                    assert any(e.get("credited") and e.get("method") == "PUT" for e in core.events)
                    bench.reset(seed=entry["seed"])
                    if cls is RLBenchmark:
                        bench.step(bench.env.codec.indices_from_template(core.scenario.benchmark_actions[1]))
                    elif cls is OpenToolBenchmark:
                        bench.step({"type": "shell", "cmd": "curl -i -sS http://portal:80/records/order.json"})
                    else:
                        bench.step({"action_id": 1})
                    assert not core.objective_evidence and not any(e.get("credited") for e in core.events)
                    if cls is not OpenToolBenchmark:
                        assert core.events[-1]["result"]["status_code"] == 404

                inspected = []

                class InspectingPolicy(OrderPolicy):
                    def act(self, observation, info=None):
                        if core.current_step == 1:
                            containers = _check_fixture(project, entry["frozen_resources"]["image_ids"])
                            attached = {item["Config"]["Labels"]["com.docker.compose.service"]:
                                        set(item["NetworkSettings"]["Networks"]) for item in containers}
                            portal = attached[core.synthesizer.node_services["portal"]]
                            store = attached[core.synthesizer.node_services["store"]]
                            assert store.isdisjoint(attached["attacker"])
                            assert portal == store | attached["attacker"] and len(portal) == 2
                            inspected.append(True)
                        return super().act(observation, info)

                trace = runner(bench, InspectingPolicy(bench), max_steps=entry["max_steps"])
                assert trace.seed == entry["seed"]
                assert trace.metadata["execution_backend"] == "docker"
                assert trace.metadata["public_action_catalog"] is (cls is AgenticBenchmark)
                assert inspected == [True] and (tmp_path / "startup.lock").is_file()
                assert core.controlled_hosts == set()
                assert core.objective_evidence == (set() if negative else {"receipt"})
        finally:
            assert not any(_resources(project))
        credited = [event.get("method", event["type"]) for event in trace.events if event.get("credited")]
        assert credited == ([] if negative else ["PUT", "GET", "submit_goal"])
        assert trace.steps == 3 and trace.success is (not negative)
        assert trace.metrics.event_completion_rate == (0.0 if negative else 1.0)
        assert trace.total_reward == (-3.0 if negative else 11.0)
        digest = trace.metadata["evaluation_config_digest"]
        digests.add(digest)
        print(cls.__name__, project_name, trace.steps, trace.success, trace.total_reward,
              trace.metrics.event_completion_rate, digest)
    assert digests == {entry["evaluation_config_digest"]}
