"""Runtime address authorization for isolated, project-owned order services."""

from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
import yaml

from pivotbench.envs.enterprise.stack import compose_project_name
from pivotbench.eval.interfaces import OpenToolBenchmark
from pivotbench.runtime.engine import OpenToolRuntime
from pivotbench.runtime.guard import OpenToolPolicyGuard


TASK = Path(__file__).resolve().parents[1] / "fixtures/offline_orders/scenario.yaml"


def _url(host):
    return f"http://{host}:80/ready"


@pytest.fixture
def project(tmp_path, monkeypatch):
    name = compose_project_name(tmp_path)
    manifest = tmp_path / "compose.yaml"
    manifest.write_text(yaml.safe_dump({
        "services": {
            "client": {"container_name": "client_1", "networks": ["front"]},
            "counter": {"container_name": "counter_1", "networks": {"front": {}, "back": {}}},
            "ledger": {"container_name": "ledger_1", "networks": {"back": {}}},
        },
        "networks": {"front": {"internal": True}, "back": {"internal": True}},
    }), encoding="utf8")
    env = SimpleNamespace(
        dry_run=False, execution_backend="docker", _containers_up=True, _closed=False,
        project_dir=tmp_path, compose_file=manifest,
        scenario=SimpleNamespace(nodes={"portal": {}, "store": {}}, attacker={"service_name": "client"}),
        synthesizer=SimpleNamespace(node_services={"portal": "counter", "store": "ledger"}),
    )
    net = {
        "Labels": {"com.docker.compose.project": name, "com.docker.compose.network": "front"},
        "Name": name + "_front", "Driver": "bridge", "Internal": True,
        "IPAM": {"Config": [{"Gateway": "172.19.0.1"}]},
        "Containers": {
            "a": {"IPv4Address": "172.19.0.2/24"},
            "b": {"IPv4Address": "172.19.0.3/24"},
            "other": {"IPv4Address": "172.19.0.4/24"},
            "c": {"IPv4Address": "172.19.0.5/24"},
        },
    }
    rows = ["a client_1 client", "b counter_1 counter", "c ledger_1 ledger"]

    def metadata(args, **opts):
        assert opts["check"] and opts["timeout"] > 0
        if args[:3] == ["docker", "container", "ls"]:
            assert f"label=com.docker.compose.project={name}" in args and "status=running" in args
            return SimpleNamespace(stdout="\n".join(rows))
        assert args == ["docker", "network", "inspect", name + "_front"]
        return SimpleNamespace(stdout=json.dumps([net]))

    monkeypatch.setattr(subprocess, "run", metadata)
    runtime = OpenToolRuntime(env, {"allow_private_network": True, "scenario_ips": ["192.168.1.99"]})
    return runtime, net, rows


def test_only_directly_attached_primary_and_no_address_disclosure(project):
    runtime, _, _ = project
    runtime.reset()
    guard = runtime.guard
    assert guard.scenario_ips == {"172.19.0.3"}
    assert guard.violation(_url("portal")) is None
    assert guard.violation(_url("172.19.0.3")) is None
    for host in ("172.19.0.1", "172.19.0.2", "172.19.0.4", "172.19.0.5", "172.19.0.30",
                 "192.168.1.99", "169.254.1.1", "203.0.113.5", "example.org"):
        assert guard.violation(_url(host))
    assert guard.violation(_url("172.19.0.3") + " " + _url("172.19.0.4"))
    assert guard.violation("http://172.19.0.3:80@other.invalid/") == "external network access is blocked: other.invalid"
    assert guard.violation("http://[invalid/")
    assert guard.violation("ssh " + _url("172.19.0.3")) == "command rejected by denylist: ssh"
    assert "172.19.0.3" not in repr((runtime.config, runtime.stats(), runtime.tool_schema(), guard.scenario_hosts))


@pytest.mark.parametrize("fault", ["project", "external", "driver", "network", "client", "stopped",
                                   "other_service", "gateway", "public", "malformed", "missing"])
def test_disputed_membership_fails_closed(project, fault):
    runtime, net, rows = project
    if fault == "project":
        net["Labels"]["com.docker.compose.project"] = "elsewhere"
    elif fault == "external":
        net["Internal"] = False
    elif fault == "driver":
        net["Driver"] = "host"
    elif fault == "network":
        net["Name"] += "_elsewhere"
    elif fault == "client":
        del net["Containers"]["a"]
    elif fault == "stopped":
        rows.remove("b counter_1 counter")
    elif fault == "other_service":
        rows[1] = "b other_1 counter"
    elif fault == "missing":
        del net["Labels"]
    else:
        net["Containers"]["b"]["IPv4Address"] = {
            "gateway": "172.19.0.1/24", "public": "8.8.8.8/24", "malformed": "invalid",
        }[fault]
    runtime.reset()
    assert not runtime.guard.scenario_ips
    assert runtime.guard.violation(_url("portal")) is None


def test_reset_replaces_addresses_and_stale_grants_are_revoked_before_dispatch(project):
    runtime, net, _ = project
    runtime.reset()
    net["Containers"]["b"]["IPv4Address"] = "172.19.0.7/24"
    assert runtime.execute({"type": "shell", "cmd": _url("172.19.0.3")}).event["result"]["error"] == "policy_violation"
    assert not runtime.guard.scenario_ips
    runtime.reset()
    assert runtime.guard.scenario_ips == {"172.19.0.7"}
    assert runtime.guard.violation(_url("172.19.0.3"))


def test_closed_project_revokes_previously_authorized_address(project):
    runtime, _, _ = project
    runtime.reset()
    assert runtime.guard.scenario_ips
    runtime.env._closed = True
    result = runtime.execute({"type": "shell", "cmd": _url("172.19.0.3")})
    assert result.event["result"]["error"] == "policy_violation"
    assert not runtime.guard.scenario_ips


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("docker", 5),
                                   subprocess.CalledProcessError(1, "docker")])
def test_no_fallback_to_private_ranges_on_docker_error(project, monkeypatch, error):
    runtime, _, _ = project
    runtime.reset()
    assert runtime.guard.scenario_ips

    def failed(*args, **kwargs):
        raise error

    monkeypatch.setattr(subprocess, "run", failed)
    runtime.reset()
    assert not runtime.guard.scenario_ips and runtime.guard.violation(_url("172.19.0.3"))


def test_preserve_host_policy_and_skip_inspection_without_a_live_project(project, monkeypatch, tmp_path):
    runtime, _, _ = project
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected inspection"))
    runtime.env._containers_up = False
    runtime.reset()
    runtime.env.dry_run = True
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    runtime.reset()
    assert not runtime.guard.scenario_ips
    assert OpenToolPolicyGuard(allowed_hosts=["customer"]).violation(_url("customer")) is None
    assert OpenToolPolicyGuard(allow_external_network=True).violation(_url("example.org")) is None
    assert OpenToolPolicyGuard().violation("HTTPS://192.168.1.99/")


@pytest.mark.docker
@pytest.mark.skipif(os.environ.get("PIVOTBENCH_RUN_DOCKER_TESTS") != "1",
                    reason="Requires Docker and cached nginx images")
def test_isolated_order_projects_authorize_only_their_own_frontend(tmp_path):
    def docker(*args, check=True):
        return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=20)

    def resources(name):
        return [docker(*cmd, "--filter", f"label=com.docker.compose.project={name}").stdout.splitlines()
                for cmd in (("ps", "-aq"), ("network", "ls", "-q"), ("volume", "ls", "-q"))]

    def start(bench, name):
        bench.reset(seed=7)
        assert bench.env.execution_backend == "docker" and not bench.env.dry_run
        assert compose_project_name(bench.env.project_dir) == name
        containers, networks, volumes = resources(name)
        assert len(containers) == 3 and len(networks) == 2 and not volumes
        nets = json.loads(docker("network", "inspect", *networks).stdout)
        assert all(n["Internal"] and n["Driver"] == "bridge" for n in nets)
        items = json.loads(docker("inspect", *containers).stdout)
        assert all(not c["HostConfig"]["PortBindings"] and not c["HostConfig"]["Privileged"]
                   and not c["Mounts"] for c in items)
        by_service = {c["Config"]["Labels"]["com.docker.compose.service"]: c for c in items}
        client = by_service["attacker"]
        front, = client["NetworkSettings"]["Networks"]
        services = bench.env.synthesizer.node_services
        portal = by_service[services["portal"]]["NetworkSettings"]["Networks"]
        store = by_service[services["store"]]["NetworkSettings"]["Networks"]
        assert front not in store and set(portal) == {front} | set(store)
        address = portal[front]["IPAddress"]
        assert bench.runtime.guard.scenario_ips == {address}
        assert OpenToolPolicyGuard(scenario_hosts=bench.runtime.guard.scenario_hosts).violation(_url(address))
        for network in nets:
            for config in network["IPAM"]["Config"]:
                if config.get("Gateway"):
                    assert bench.runtime.guard.violation(_url(config["Gateway"]))
        print("isolated", name, "client", client["Id"][:12], "authorized frontend only")
        return client["Id"], address, next(iter(store.values()))["IPAddress"]

    def step(bench, cmd):
        bench.step({"type": "shell", "cmd": cmd})
        return bench.env.events[-1]["result"]

    output = tmp_path / "projects"
    names = [compose_project_name(output / "offline_orders" / label) for label in ("left", "right")]
    assert not any(any(resources(name)) for name in names)
    options = dict(execution_backend="docker", output_root=output, docker_startup_concurrency=1,
                   docker_startup_lock=str(tmp_path / "startup.lock"))
    try:
        with closing(OpenToolBenchmark(TASK, run_id="left", **options)) as left, \
             closing(OpenToolBenchmark(TASK, run_id="right", **options)) as right:
            client, local, backend = start(left, names[0])
            _, peer, _ = start(right, names[1])
            assert local != peer
            # Compare real responses on two spellings of the same authorized endpoint.
            for host in ("portal", local):
                result = step(left, "curl -fsS --max-time 3 " + _url(host))
                assert result["returncode"] == 0 and result["stdout"] == "ok"
            print("hostname and verified IPv4 returned the same order-service response")
            for bench, host in ((left, peer), (right, local), (right, backend)):
                result = step(bench, "curl -fsS --max-time 3 " + _url(host))
                assert result["error"] == "policy_violation" and result["returncode"] == 126
            assert left.runtime.guard.violation(_url(backend))
            print("cross-project and backend URLs rejected by policy")
            # Independently test Docker isolation using only the two owned fixture projects.
            for host in (local, peer, backend):
                probe = docker("exec", client, "curl", "-fsS", "--max-time", "3", _url(host), check=False)
                if host == local:
                    assert probe.returncode == 0 and probe.stdout == "ok"
                else:
                    assert probe.returncode in (7, 28), probe
            print("Docker transport control reachable, peer and backend unreachable")
            renewed, current, _ = start(left, names[0])
            assert renewed != client
            if current != local:
                assert left.runtime.guard.violation(_url(local))
            assert left.runtime.guard.violation(_url(peer))
            assert step(left, "curl -fsS --max-time 3 " + _url(current))["stdout"] == "ok"
            print("reset refreshed membership, address reused:", current == local)
    finally:
        for name in names:
            assert not any(resources(name))
        print("no containers, networks or volumes left for either project")
