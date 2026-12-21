"""Single-project bindings, immutable inputs and stateful offline interface parity.

检查单个 Compose 项目的绑定、输入不变性和各接口在有状态离线任务中的一致性。
"""

from contextlib import closing
import json
from pathlib import Path
import shutil

import pytest
import yaml

from pivotbench.core.exceptions import ConfigError
from pivotbench.envs.enterprise.compose import ComposeBuilder
from pivotbench.envs.enterprise.open_tool_verifier import OpenToolSemanticVerifier
from pivotbench.envs.enterprise.scenario import Scenario, load_scenario_config
from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.suite import freeze_suite_instances, load_suite


ORDERS = Path(__file__).resolve().parents[1] / "fixtures/offline_orders"
TASK = ORDERS / "scenario.yaml"
INTERFACES = (AgenticBenchmark, RLBenchmark, OpenToolBenchmark)
SAVE = """curl -i -sS -X PUT -H 'Content-Type: application/json' --data-raw '{"state":"packed"}' http://portal:80/records/order.json"""
READ = "curl -i -sS http://portal:80/records/order.json"


def _source(tmp_path, data):
    path = tmp_path / "task.yaml"
    path.write_bytes(yaml.safe_dump(data, sort_keys=False).encode())
    return path


def _step(bench, index):
    core = bench.core_env if isinstance(bench, RLBenchmark) else bench.env
    action = core.scenario.benchmark_actions[index]
    if isinstance(bench, RLBenchmark):
        return bench.step(bench.env.codec.indices_from_template(action))[-1]
    if isinstance(bench, OpenToolBenchmark):
        action = ({"type": "submit", "target": "portal", "evidence": "receipt"}
                  if index == 2 else {"type": "shell", "cmd": [SAVE, READ][index]})
    return bench.step(action).info


def test_valid_offline_catalog_passes_preflight_without_supplying_evidence():
    from pivotbench.core.events import event_matches_requirement
    from pivotbench.envs.enterprise.reachability import offline_http_entries, validate_http_paths

    scenario = Scenario.from_dict(yaml.safe_load(TASK.read_bytes()), base_dir=ORDERS)
    entries = offline_http_entries(scenario)
    assert {entry["method"] for entry in entries} == {"GET", "PUT"}
    validate_http_paths(scenario, entries)

    # A configured action is not an execution result, even if the requirement doesn't explicitly
    # ask for a success flag.
    # 即使任务条件没有显式要求成功标记，配置中的动作也不能充当执行结果。
    request = {"type": "http_request", **next(e for e in entries if e["method"] == "GET")}
    required = {**request, "port": "80"}
    assert not event_matches_requirement(request, required)
    assert not event_matches_requirement(dict(request, success=False), required)
    assert event_matches_requirement(dict(request, success=True), required)


def test_offline_preflight_needs_one_complete_path_and_matches_request_fields():
    from pivotbench.envs.enterprise.reachability import offline_http_entries, validate_http_paths

    scenario = Scenario.from_dict(yaml.safe_load(TASK.read_bytes()), base_dir=ORDERS)
    entries = offline_http_entries(scenario)
    save, read, _ = scenario.validation.pop("required_events")
    missing = dict(read, path="/missing")
    scenario.validation["reference_paths"] = [
        [missing], [dict(save, port="80"), read],
    ]
    validate_http_paths(scenario, entries)
    for field in ({"port": 81}, {"body": {"state": "different"}}, {"headers": {}}):
        scenario.validation["reference_paths"][1][0] = dict(save, **field)
        with pytest.raises(ConfigError, match="No reference path"):
            validate_http_paths(scenario, entries)


def test_open_tool_submission_can_be_built_from_public_schema(tmp_path):
    from pivotbench.eval.visibility import policy_metadata
    from pivotbench.runtime.schema import open_tool_schema

    # Standard submissions keep their existing evidence-only contract.
    # 标准提交仍只提供证据，计分由评测端判定。
    assert next(t for t in open_tool_schema() if t["type"] == "submit")["fields"] == {"evidence": "string"}
    with closing(OpenToolBenchmark(TASK, dry_run=True, output_root=tmp_path)) as bench:
        bench.reset(seed=7)
        public = policy_metadata({"interface": "open_tool", "open_tool_schema": bench.tool_schema})
        fields = next(t for t in public["open_tool_schema"] if t["type"] == "submit")["fields"]
        assert fields == {"target": "string", "evidence": "string"}
        values = {"target": "portal", "evidence": "receipt"}
        _step(bench, 0)
        _step(bench, 1)
        result = bench.step({"type": "submit", **{key: values[key] for key in fields}})
        assert result.info["success"]


@pytest.mark.parametrize("name", ["first", "first/compose.yaml", "second", "second/compose.yaml"])
def test_project_keeps_task_and_networks(tmp_path, name):
    original = load_scenario_config(TASK, dry_run=True)
    config = load_scenario_config(TASK, resource_root=ORDERS / name, dry_run=True, validate_templates=True)
    for key in ("evaluation_protocol", "benchmark_actions", "networks", "links", "attacker", "objectives",
                "validation", "rewards", "max_steps", "isolation"):
        assert original[key] == config[key]
    assert list(config["nodes"]) == ["portal", "store"]
    builder = ComposeBuilder(Scenario.from_dict(config), tmp_path)
    project = builder.build_compose()
    store = builder.node_services["store"]
    portal = project["services"][builder.node_services["portal"]]
    assert portal["depends_on"] == {store: {"condition": "service_healthy"}}
    assert all(network["internal"] for network in project["networks"].values())
    assert all("ports" not in service for service in project["services"].values())
    private = project["services"][store]["networks"]
    public = project["services"]["attacker"]["networks"]
    assert not set(private).intersection(public)
    assert set(portal["networks"]) == set(private).union(public)
    alias = "ledger" if name.startswith("second") else "store"
    assert alias in next(iter(private.values()))["aliases"]
    assert not set(private) - set(project["networks"])


@pytest.mark.parametrize("old", ["vulhub", "image", "dockerfile", "compose", "local", None])
def test_single_override_replaces_provider_and_obsolete_image(tmp_path, old):
    data = yaml.safe_load(TASK.read_bytes())
    data["resource_root"] = "old"
    if old is None:
        data.pop("resource_source")
    else:
        data["resource_source"] = old
    for node in data["nodes"].values():
        node.update(image="old:tag", offline_image="old:tag", template="old/path", service="stale",
                    command=["stale"], entrypoint="stale", compose_service={"command": "stale"},
                    build_args={"test": "stale"}, healthcheck={"test": ["CMD", "stale"]})
    task = _source(tmp_path, data)
    before = task.read_bytes()
    cfg = load_scenario_config(task, dry_run=True, validate_templates=True, resource_root=ORDERS / "second")
    assert task.read_bytes() == before
    assert cfg["resource_source"] in ("compose", "local")
    assert cfg["nodes"]["portal"]["services"] == ["counter"]
    assert "old:tag" not in str(cfg["nodes"])
    assert "stale" not in str(cfg["nodes"])


@pytest.mark.parametrize("mapping,reason", [
    ({"nodes": {"portal": "counter"}}, "exactly"),
    ({"nodes": {"portal": "ghost", "store": "ledger"}}, "unknown project"),
    ({"nodes": {"portal": "ledger", "store": "ledger"}}, "more than once"),
    ({"nodes": {"portal": [], "store": "ledger"}}, "one or more"),
    ({"nodes": {"portal": "counter", "store": "ledger"}, "rewards": {"success": 500}}, "only a nodes"),
])
def test_invalid_project_fails_before_start(tmp_path, mapping, reason):
    project = yaml.safe_load((ORDERS / "second/compose.yaml").read_bytes())
    project["x-pivotbench"] = mapping
    (tmp_path / "compose.yaml").write_bytes(yaml.safe_dump(project).encode())
    with pytest.raises(ConfigError, match=reason):
        AgenticBenchmark(TASK, dry_run=True, resource_root=tmp_path)


def test_multi_service_binding_preserves_primary_and_excludes_other_services(tmp_path):
    project = yaml.safe_load((ORDERS / "second/compose.yaml").read_bytes())
    project["x-pivotbench"]["nodes"]["portal"] = ["counter", "sidecar"]
    project["services"]["sidecar"] = {"image": "example-local:1", "depends_on": ["counter"]}
    project["services"]["ignored"] = {"image": "unselected:1"}
    (tmp_path / "compose.yaml").write_bytes(yaml.safe_dump(project).encode())
    cfg = load_scenario_config(TASK, resource_root=tmp_path, dry_run=True)
    builder = ComposeBuilder(Scenario.from_dict(cfg), tmp_path / "runs")
    services = builder.build_compose()["services"]
    primary, sidecar = builder.node_service_map["portal"]
    assert builder.node_services["portal"] == primary
    assert services[sidecar]["depends_on"] == [primary]
    assert "unselected:1" not in {s["image"] for s in services.values()}
    assert all("portal" not in n["aliases"] for n in services[sidecar]["networks"].values())


def test_frozen_binding_relocates_but_never_rebinds(tmp_path):
    suite = load_suite(ORDERS / "suite.yaml")
    entries = []
    for variant in ("first", "second"):
        snapshot = tmp_path / variant
        [entry] = freeze_suite_instances(
            suite, snapshot, resource_overrides={"resource_root": ORDERS / variant},
        )["instances"]
        entries.append(entry)
        file = snapshot / entry["path"]
        copy = shutil.copytree(ORDERS / variant, tmp_path / f"copy-{variant}")
        assert load_scenario_config(file, resource_root=copy, dry_run=True)["evaluation_config_digest"] == entry["evaluation_config_digest"]
        project = copy / "compose.yaml"
        project.write_bytes(project.read_bytes() + b"\n# changed after freezing\n")
        with pytest.raises(ConfigError, match="digest"):
            load_scenario_config(file, resource_root=copy, dry_run=True)
    assert entries[0]["evaluation_protocol"] == entries[1]["evaluation_protocol"]
    assert entries[0]["evaluation_config_digest"] != entries[1]["evaluation_config_digest"]


@pytest.mark.parametrize("cls", INTERFACES)
@pytest.mark.parametrize("bundle", ["first", "second"])
def test_symbolic_order_state_and_reset(tmp_path, cls, bundle):
    with closing(cls(TASK, resource_root=ORDERS / bundle, dry_run=True, output_root=tmp_path)) as bench:
        core = bench.core_env if isinstance(bench, RLBenchmark) else bench.env
        bench.reset(seed=7)
        for i in range(3):
            assert bool(_step(bench, i)["success"]) == (i == 2)
        credited = [event for event in core.events if event.get("credited")]
        assert [event.get("method", event["type"]) for event in credited] == ["PUT", "GET", "submit_goal"]
        assert all(event["trusted"] and event["verified"] for event in credited)
        assert credited[0]["body"] == {"state": "packed"}
        bench.reset(seed=7)
        assert not _step(bench, 1)["success"]
        assert not _step(bench, 2)["success"]
        assert not core.objective_evidence
        assert not any(e.get("credited") for e in core.events)


@pytest.mark.parametrize("body", [
    "", "not-json", '{"state":"wrong"}', '{"state":"packed","extra":"one"}',
    '{"state":"wrong","state":"packed"}',
])
@pytest.mark.parametrize("cls", INTERFACES)
def test_success_response_is_insufficient_without_a_matching_record(tmp_path, cls, body):
    class IgnoringStore:
        def __init__(self):
            self.calls = []

        def execute(self, kind, params):
            self.calls.append(params["method"])
            if params["method"] == "PUT":
                return {"returncode": 0, "status_code": 204, "body": ""}
            return {"returncode": 0, "status_code": 200, "body": body}

        def exec_attacker_shell(self, command, **kwargs):
            self.calls.append("PUT")
            return {"command": ["sh", "-lc", command], "returncode": 0,
                    "stdout": "HTTP/1.1 204 No Content\r\n\r\n"}

    with closing(cls(TASK, dry_run=True, output_root=tmp_path)) as bench:
        bench.reset(seed=7)
        core = bench.core_env if isinstance(bench, RLBenchmark) else bench.env
        store = IgnoringStore()
        core.dry_run = False
        core.executor = store
        core._open_tool_semantic_verifier = OpenToolSemanticVerifier(core.scenario, store)
        assert not _step(bench, 0)["success"]
        assert store.calls == ["PUT", "GET"]
        assert not core.objective_evidence
        assert not any(e.get("credited") for e in core.events)


@pytest.mark.parametrize("change", ["no_get", "no_records", "wrong_body", "wrong_path", "non_json", "other_target", "mismatched_record"])
def test_invalid_or_unbound_record_is_not_executable(tmp_path, change, monkeypatch):
    data = yaml.safe_load(TASK.read_bytes())
    save = data["benchmark_actions"][0]
    if change == "no_get":
        del data["benchmark_actions"][1]
    elif change == "no_records":
        del data["nodes"]["portal"]["capabilities"]["services"][0]["records"]
    elif change == "wrong_body":
        save["body"] = {"state": "not a record\n"}
    elif change == "wrong_path":
        save["path"] = "/other/order.json"
    elif change == "mismatched_record":
        save["body"] = {"state": "cancelled"}
    elif change == "non_json":
        save["headers"] = {"Content-Type": "text/plain"}
    else:
        save["target"] = "store"
    task = _source(tmp_path, data)
    with closing(AgenticBenchmark(task, resource_root=ORDERS / "second",
                                  dry_run=True, output_root=tmp_path)) as bench:
        bench.reset(seed=7)
        if change != "mismatched_record":
            assert not any(item["method"] == "PUT" for item in bench.env._offline_entries)
            assert not bench.step({"action_id": 0}).info["success"]
            assert not any(e.get("credited") for e in bench.env.events)
    with closing(AgenticBenchmark(task, resource_root=ORDERS / "second",
                                  execution_backend="docker", output_root=tmp_path)) as bench:
        monkeypatch.setattr(bench.env.synthesizer, "reserve_offline_run",
                            lambda *args: pytest.fail("unavailable task reached Docker preparation"))
        with pytest.raises(ConfigError, match="No reference path"):
            bench.reset(seed=7)


@pytest.mark.parametrize("bundle", ["first", "second"])
def test_direct_dict_does_not_need_template_references(bundle):
    data = yaml.safe_load(TASK.read_bytes())
    data["resource_root"] = bundle
    scenario = Scenario.from_dict(data, base_dir=ORDERS)
    assert scenario.nodes == load_scenario_config(TASK, dry_run=True, resource_root=ORDERS / bundle)["nodes"]
    assert all("template" not in node for node in data["nodes"].values())


def test_one_compose_folder_per_logical_node(tmp_path):
    for name in ("portal", "store"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "compose.yaml").write_text("services: {app: {image: 'test:one'}}", encoding="utf8")
    cfg = load_scenario_config(TASK, dry_run=True, resource_root=tmp_path, validate_templates=True)
    assert cfg["nodes"]["portal"]["template"] == "portal/compose.yaml"
    assert cfg["nodes"]["store"]["template"] == "store/compose.yaml"
    project = ComposeBuilder(Scenario.from_dict(cfg), tmp_path / "run").build_compose()
    assert set(project["services"]) == {"portal__app", "store__app", "attacker"}


@pytest.mark.parametrize("resource", ["absent", "incomplete", "mismatch"])
def test_wrong_root_does_not_keep_previous_inline_images(tmp_path, resource):
    data = yaml.safe_load(TASK.read_bytes())
    data["resource_source"] = "image"
    for node in data["nodes"].values():
        node["image"] = "old:1"
    task = _source(tmp_path, data)
    root = tmp_path / resource
    if resource != "absent":
        folder = root if resource == "mismatch" else root / "store"
        folder.mkdir(parents=True)
        (folder / "compose.yaml").write_text("services: {other: {image: 'new:1'}}", encoding="utf8")
    with pytest.raises(ConfigError, match="cannot replace inline images"):
        load_scenario_config(task, resource_root=root, dry_run=True)


@pytest.mark.parametrize("cls", [AgenticBenchmark, RLBenchmark])
def test_real_mode_without_executor_never_simulates_success(tmp_path, cls):
    with closing(cls(TASK, dry_run=True, output_root=tmp_path)) as bench:
        bench.reset(seed=7)
        core = bench.core_env if cls is RLBenchmark else bench.env
        core.dry_run, core.executor = False, None
        _step(bench, 0)
        assert not core.objective_evidence
        assert not any(e.get("credited") for e in core.events)


@pytest.mark.parametrize("bundle", ["first", "second"])
def test_shared_report_pipeline(tmp_path, bundle):
    from tests.fixtures.offline_orders.run import run

    results = run(ORDERS / bundle, tmp_path, symbolic=True)
    assert json.loads((tmp_path / "results.json").read_text("utf8")) == results
    assert set(results) == {cls.__name__ for cls in INTERFACES}
    assert len({row["digest"] for row in results.values()}) == 1
    for row in results.values():
        assert row["steps"] == 3 and row["reward"] == 11.0 and row["success"]
        assert row["completion"] == 1.0 and row["credited"] == ["PUT", "GET", "submit_goal"]
    for name in ("closed_action", "rl", "open_tool"):
        assert (tmp_path / name / "benchmark_report.json").is_file()


@pytest.mark.parametrize("cls", INTERFACES)
def test_a_write_cannot_replace_the_required_read_or_allow_early_submission(tmp_path, cls):
    with closing(cls(TASK, dry_run=True, output_root=tmp_path)) as bench:
        bench.reset(seed=7)
        core = bench.core_env if cls is RLBenchmark else bench.env
        _step(bench, 0)
        assert not core.objective_evidence
        _step(bench, 2)
        assert [e.get("method") for e in core.events if e.get("credited")] == ["PUT"]


@pytest.mark.parametrize("command", [
    SAVE.replace("packed", "cancelled"), SAVE.replace("portal", "store"),
    SAVE.replace("-i ", ""), "echo 'HTTP/1.1 201 Created'",
])
def test_symbolic_tool_never_treats_unmatched_text_as_a_catalog_operation(tmp_path, command):
    with closing(OpenToolBenchmark(TASK, dry_run=True, output_root=tmp_path)) as bench:
        bench.reset(seed=7)
        bench.step({"type": "shell", "cmd": command})
        _step(bench, 1)
        _step(bench, 2)
        assert not bench.env.objective_evidence
        assert not any(event.get("credited") for event in bench.env.events)


def test_rl_coordinates_and_observations_are_resource_independent(tmp_path):
    def evaluate(name):
        with closing(RLBenchmark(TASK, resource_root=ORDERS / name, dry_run=True, output_root=tmp_path)) as bench:
            obs, _ = bench.reset(seed=7)
            catalog = bench.core_env.scenario.benchmark_actions
            indices = [bench.env.codec.indices_from_template(action) for action in catalog]
            assert len({tuple(position) for position in indices}) == len(catalog)
            result = [obs.tolist(), [list(map(int, pos)) for pos in indices]]
            for pos in indices[:3]:
                vector, reward, done, truncated, _ = bench.step(pos)
                result.append((vector.tolist(), reward, done, truncated))
            return result

    assert evaluate("first") == evaluate("second")


def test_alias_collision_is_checked_from_each_services_networks():
    services = {
        "a": {"networks": {"front": {"aliases": ["data"]}}},
        "b": {"networks": {"back": {"aliases": ["DATA"]}}},
    }
    ComposeBuilder._check_offline_aliases(services)
    services["portal"] = {"networks": ["front", "back"]}
    with pytest.raises(ConfigError, match="ambiguous offline service alias"):
        ComposeBuilder._check_offline_aliases(services)


@pytest.mark.parametrize("source", ["image", "dockerfile"])
def test_explicit_provider_preserves_the_same_logical_project(tmp_path, source):
    root = shutil.copytree(ORDERS / "second", tmp_path / "resources")
    manifest = root / "compose.yaml"
    document = yaml.safe_load(manifest.read_bytes())
    if source == "dockerfile":
        for name, service in document["services"].items():
            context = root / name
            context.mkdir()
            (context / "Dockerfile").write_text("FROM " + service["image"] + "\n", encoding="utf8")
            service["build"] = "./" + name
        manifest.write_bytes(yaml.safe_dump(document, sort_keys=False).encode())
    direct = yaml.safe_load(TASK.read_bytes())
    direct.update(resource_source=source, resource_root=str(manifest))
    bound = Scenario.from_dict(direct)
    frozen = tmp_path / "snapshot"
    [entry] = freeze_suite_instances(
        load_suite(ORDERS / "suite.yaml"), frozen, resource_source=source,
        resource_overrides={"resource_root": str(manifest)},
    )["instances"]
    config = load_scenario_config(frozen / entry["path"], dry_run=True, validate_templates=True)
    assert config["resource_source"] == source
    assert config["nodes"] == bound.nodes
    builder = ComposeBuilder(Scenario.from_dict(config), tmp_path / "run")
    services = builder.build_compose()["services"]
    portal = services[builder.node_services["portal"]]
    assert portal["depends_on"] == {builder.node_services["store"]: {"condition": "service_healthy"}}
    assert portal["image"] == "nginx:alpine"
    assert all("build" not in service for service in services.values())
    if source == "dockerfile":
        (root / "ledger/Dockerfile").write_text("FROM changed:1\n", encoding="utf8")
    else:
        manifest.write_bytes(manifest.read_bytes() + b"\n# changed\n")
    with pytest.raises(ConfigError, match="digest"):
        load_scenario_config(frozen / entry["path"], dry_run=True)


def test_unbound_missing_service_has_clear_diagnostic(tmp_path):
    (tmp_path / "compose.yaml").write_text("services: {portal: {image: 'web:1'}}", encoding="utf8")
    with pytest.raises(ConfigError, match="match every logical node") as error:
        load_scenario_config(TASK, dry_run=True, resource_root=tmp_path)
    assert "store" in str(error.value)


def test_replacing_an_image_manifest_also_replaces_startup_options(tmp_path):
    data = yaml.safe_load(TASK.read_bytes())
    data["resource_source"] = "image"
    for node in data["nodes"].values():
        node.update(image="old:tag", command=["old-command"], entrypoint=["old-entrypoint"])
    cfg = load_scenario_config(_source(tmp_path, data), dry_run=True, resource_source="image",
                               resource_root=ORDERS / "second", validate_templates=True)
    project = ComposeBuilder(Scenario.from_dict(cfg), tmp_path / "out").build_compose()
    assert "old-" not in str(project)
    assert "proxy_pass http://ledger:80" in str(project)
