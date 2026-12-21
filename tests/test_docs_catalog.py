"""Check the public catalog against the local scenario definitions.

对照本地场景定义核对官网目录。
"""

from pathlib import Path
import re
import runpy
import shlex

import pytest
import yaml

from pivotbench.scenario import load_scenario_set
from pivotbench.scenario.sets import read_registry, registered_collection
from scripts.maintain_scenarios import REGISTRY, catalog as build_catalog
from pivotbench.suite import generate_instance_manifest, load_suite


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


@pytest.mark.filterwarnings("error::ResourceWarning")
@pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")
@pytest.mark.parametrize("lang", ["en", "zh"])
def test_gateway_collection_walkthrough(lang, tmp_path, monkeypatch, capsys):
    import json
    from examples import gateway

    monkeypatch.chdir(tmp_path)
    content = DOCS / "content" / lang
    root = tmp_path / "gateway-lab"

    def blocks(name, syntax="yaml"):
        folder = content if name in {"custom-resources", "task-variants"} else content / "collections"
        page = folder / f"{name}.md"
        return re.findall(r"```" + syntax + r"\n(.*?)\n```", page.read_text(encoding="utf-8"), re.S)

    def run_script(name, index=None):
        snippets = blocks(name, "python")
        if index is None:
            [code] = snippets
        else:
            code = snippets[index]
        script = tmp_path / f"{name}.py"
        script.write_text(code, encoding="utf-8")
        runpy.run_path(str(script))

    def run_command(name):
        command, = [line for block in blocks(name, "bash") for line in block.splitlines()
                    if line.startswith("python -m examples.gateway rule --root gateway-lab ") and "--backend" not in line]
        return gateway.main(shlex.split(command)[3:])

    def check_output(name):
        command, = [line for block in blocks(name, "bash") for line in block.splitlines()
                    if line.startswith("python -c ")]
        code = shlex.split(command)[2]
        capsys.readouterr()
        exec(code, {})
        assert capsys.readouterr().out.strip() == blocks(name, "text")[-1]

    # Follow the visible steps in order, starting with an empty directory.
    # 从空目录开始，依次执行文档中的步骤。
    setup = blocks("specification", "bash")[0].splitlines()
    assert setup[0] == "python -m pip install ."
    for line in setup[1:]:
        command, directory = shlex.split(line)
        assert command == "mkdir"
        Path(directory).mkdir()
    [manifest] = blocks("specification")
    (root / "manifest.yaml").write_text(manifest, encoding="utf-8")
    check_output("specification")

    gateway_service, intranet_service, _optional_mapping = blocks("custom-resources")
    compose = gateway_service + "\n" + intranet_service
    (root / "resources/compose.yaml").write_text(compose, encoding="utf-8")
    check_output("custom-resources")

    member = root / "scenarios/access.yaml"
    access = "\n".join(blocks("sources"))
    member.write_text(access, encoding="utf-8")
    check_output("sources")
    access += "\n" + "\n".join(blocks("scoring"))
    member.write_text(access, encoding="utf-8")
    check_output("scoring")

    test, train = blocks("manifest")
    (root / "suites/test.yaml").write_text(test, encoding="utf-8")
    (root / "suites/train.yaml").write_text(train, encoding="utf-8")
    # The hand-written collection must match the shipped reference semantically.
    # 手写场景集的语义应与随包提供的参考实现一致。
    for path in root.rglob("*.yaml"):
        reference = ROOT / "examples/gateway-lab" / path.relative_to(root)
        assert yaml.safe_load(path.read_text(encoding="utf-8")) == yaml.safe_load(reference.read_text(encoding="utf-8"))
    run_script("manifest")
    assert blocks("manifest", "text")[-1] in capsys.readouterr().out
    traces = run_command("gateway")
    assert blocks("gateway", "text")[0] in capsys.readouterr().out
    assert [(row.seed, row.success) for row in traces] == [(42, True), (43, True)]
    assert all(t.metadata["stage_completion"] == {"policy_check": 1, "confirmation": 1}
               and t.metadata["first_incomplete_stage"] == "done" for t in traces)
    assert "Scenario set: gateway-lab (1.0.0)" in Path("runs/gateway/rule/benchmark_report.md").read_text(encoding="utf-8")
    run_script("results")
    assert blocks("results", "text")[0] in capsys.readouterr().out
    reference_report = json.loads(Path("runs/gateway/rule/benchmark_report.json").read_bytes())
    extra = Path("runs/gateway/llm/benchmark_report.json")
    extra.parent.mkdir()
    extra.write_text(json.dumps(reference_report), encoding="utf-8")
    with pytest.raises(ValueError, match="baseline_id"):
        run_script("results")

    # Use a second, independently generated report with the same scores.
    # 使用另一份独立生成且分数相同的报告。
    from examples.quickstart._lib.llm import Completion

    class ScriptedChat:
        model_name = "scripted"

        def __init__(self, *args, **kwargs):
            self.choices = iter([0, 1, 2] * 2)

        def complete(self, **kwargs):
            return Completion(json.dumps({"action_id": next(self.choices)}))

    monkeypatch.setattr(gateway, "OpenAIChatModel", ScriptedChat)
    second = tmp_path / "independent"
    gateway.main(["llm", "--root", str(root), "--suite", "test", "--output", str(second)])
    reference_report = json.loads((second / "benchmark_report.json").read_bytes())
    assert all(row["success"] for row in reference_report["episodes"])
    reference_report["episodes"].reverse()
    extra.write_text(json.dumps(reference_report), encoding="utf-8")
    run_script("results")
    reference_report["scoring_profile"] = {"success": True}
    extra.write_text(json.dumps(reference_report), encoding="utf-8")
    with pytest.raises(ValueError, match="scoring_profile"):
        run_script("results")
    reference_report.pop("scoring_profile")
    reference_report["episodes"][0]["instance_id"] = "other"
    extra.write_text(json.dumps(reference_report), encoding="utf-8")
    with pytest.raises(ValueError, match="instance_id"):
        run_script("results")
    run_script("gateway")
    failed = gateway.main(["rule", "--root", "gateway-negative", "--suite", "test"])
    assert all(not t.success and t.metrics.event_completion_rate == pytest.approx(1 / 3) for t in failed)
    assert all(t.metadata["stage_completion"] == {"policy_check": .5, "confirmation": 0}
               and t.metadata["first_incomplete_stage"] == "policy_check" for t in failed)

    def digests(suite):
        entries = generate_instance_manifest(suite)["instances"]
        assert all(item["frozen_resources"]["sha256"] for item in entries)
        return [item["evaluation_config_digest"] for item in entries]

    collection = load_scenario_set(root)
    assert collection.names("suites") == ["test", "train"]
    expected = digests(load_suite("test", scenario_set_root=collection))
    reference = tmp_path / "reference.yaml"
    reference.write_text(blocks("suite-reference")[0], encoding="utf-8")
    assert digests(load_suite(reference, scenario_set_root=collection)) == expected

    objective, events, compare = blocks("suites")
    variant = yaml.safe_load(access)
    variant.update(scenario_id="gateway_recheck", max_steps=4)
    variant.update(yaml.safe_load(objective))
    # Reuse the YAML anchors from the original scenario.
    # 复用原场景中的 YAML 锚点。
    variant["validation"]["required_events"] = yaml.safe_load(
        access.split("  required_events:")[0] + events
    )["validation"]["required_events"]
    (root / "scenarios/recheck.yaml").write_text(yaml.safe_dump(variant, sort_keys=False), encoding="utf-8")
    (root / "suites/compare.yaml").write_text(compare, encoding="utf-8")
    traces = run_command("suites")
    assert len(traces) == 4 and all(t.success for t in traces)
    assert all(t.metadata["first_incomplete_stage"] == "done" for t in traces)
    assert sorted(t.metadata["max_steps"] for t in traces) == [3, 3, 4, 4]
    # The collection guide defines the pairs. The diagnostics guide analyzes this report.
    # 场景集指南定义配对关系，诊断指南分析同一份报告。
    assert "(../task-variants.md)" in (content / "collections/comparisons.md").read_text(encoding="utf-8")
    capsys.readouterr()
    run_script("task-variants", 0)
    assert capsys.readouterr().out.strip() == blocks("task-variants", "text")[0]
    run_script("task-variants", 1)
    assert capsys.readouterr().out.strip() == "-0.5"
    before = digests(load_suite("compare", scenario_set_root=root))

    defaults, registration, compact = blocks("profiles")
    (root / "profiles").mkdir()
    (root / "profiles/gateway.yaml").write_text(defaults, encoding="utf-8")
    (root / "manifest.yaml").write_text(manifest + "\n" + registration, encoding="utf-8")
    for member in (root / "scenarios").glob("*.yaml"):
        data = yaml.safe_load(member.read_text(encoding="utf-8"))
        for key in ("benchmark", "isolation"):
            del data[key]
        data.update(yaml.safe_load(compact))
        member.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    assert digests(load_suite("test", scenario_set_root=root)) == expected
    assert digests(load_suite("compare", scenario_set_root=root)) == before
    run_script("publish")
    assert "compare gateway_compare 4" in capsys.readouterr().out


@pytest.fixture(scope="module")
def catalog():
    return build_catalog(compile_tasks=False)


def test_catalog_matches_registered_collections(catalog, monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("PIVOTBENCH_SCENARIO_SET_ROOT", raising=False)
    default, entries = read_registry(REGISTRY)
    assert [row["id"] for row in catalog] == list(entries)
    assert load_scenario_set().scenario_set_id == default
    for row in catalog:
        entry = entries[row["id"]]
        if "path" not in entry:
            continue
        collection = registered_collection(REGISTRY, row["id"], entry)
        assert row["source"] == entry["source"]
        assert row["version"] == collection.version
        assert row["scenarios"] == len(collection.names("scenarios"))
        suites = [load_suite(collection.suite_path(name), scenario_set_root=collection)
                  for name in collection.names("suites")]
        assert row["suites"] == len(suites)
        assert row["instances"] == sum(len(s.iter_runs()) for s in suites)


def test_paper_collection_documented_schedules(catalog):
    collection = load_scenario_set(ROOT / "scenarios/enterprise-network-example")
    official = next(item for item in catalog if item["id"] == collection.scenario_set_id)
    assert official["path"] == f"/docs/collections/{official['id']}/"
    assert official["version"] == collection.identity["version"]
    assert official["source"] == "official"
    for lang, field in (("en", "name"), ("zh", "nameZh")):
        page = DOCS / "content" / lang / "collections/enterprise-network-example/index.md"
        heading = next(line[2:] for line in page.read_text(encoding="utf-8").splitlines() if line.startswith("# "))
        assert heading == official[field]
    assert official["scenarios"] == len(collection.names("scenarios"))
    assert official["suites"] == len(collection.names("suites"))
    schedules = set()
    instances = 0
    for name in collection.names("suites"):
        suite = load_suite(name, scenario_set_root=collection)
        runs = suite.iter_runs()
        instances += len(runs)
        assert {seed for _, seed, _ in runs} == set(range(42, 47))
        budget, = {steps for _, _, steps in runs}
        schedules.add(f"| `{name}` | `{suite.suite_id}` | {budget} |")
    assert instances == official["instances"]
    for lang in ("zh", "en"):
        table = DOCS / "content" / lang / "collections/enterprise-network-example/suites.md"
        lines = table.read_text(encoding="utf-8").splitlines()
        assert {line for line in lines if line.startswith("| `")} == schedules


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_existing_collection_walkthrough(lang, tmp_path, monkeypatch, capsys):
    """Exercise the documented symbolic control and the report readers, without external policies.

    验证文档中的模拟对照实验和报告读取流程，不调用外部策略。
    """
    from pivotbench.cli.main import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PIVOTBENCH_SCENARIO_SET_ROOT", raising=False)
    content = DOCS / "content" / lang

    def block(page, syntax="python"):
        file = content / (page + ".md")
        [code] = re.findall(r"```" + syntax + r"\n(.*?)\n```", file.read_text(encoding="utf8"), re.S)
        return code

    # Resolve the checkout registry while keeping reports in the temporary directory.
    # 读取源码目录中的注册表，将报告写入临时目录。
    ns = {}
    exec(block("scenarios"), ns)
    exec(block("collections/selection"), ns)
    assert len(ns["runs"]) == 50
    assert ns["runs"][0][0].scenario_id == "easy_test_00"
    selection = block("collections/integrity", "yaml")
    pinned = tmp_path / "selection.yaml"
    pinned.write_text(selection, encoding="utf-8")
    exec(block("collections/integrity"), ns)
    assert ns["suite"].suite_id == "easy_test"
    for page, split, expected in [
        ("collections/run", "test", "50 symbolic 0.0"),
        ("collections/enterprise-network-example/experiments", "perturb", "50 0.0"),
    ]:
        command = shlex.split(block(page, "bash"))
        assert command == [
            "pivotbench-benchmark", "--scenario-set-root", "enterprise-network-example",
            "--suite", f"easy/{split}", "--interface", "closed_action", "--dry-run",
            "--baseline-id", "wait", "--output-dir", f"runs/suites/easy-{split}",
        ]
        main(command[1:])
        exec(block(page), ns)
        assert expected in capsys.readouterr().out
    assert ns["first"]["n_common_events"] == 8


def test_generic_collection_guides_are_independent_of_the_official_release():
    sidebar = (DOCS / "sidebars.js").read_text(encoding="utf-8")
    assert "collections/enterprise-network-example" not in sidebar
    assert "collections/community" not in sidebar
    for lang in ("en", "zh"):
        content = DOCS / "content" / lang
        guides = content / "collections"
        assert not (guides / "community.md").exists()
        for page in [content / "scenarios.md", content / "custom-resources.md", *guides.glob("*.md")]:
            # Only the existing-collection walkthrough uses a concrete registered example.
            # 仅在运行已有场景集的教程中引用具体的注册示例。
            if page.stem in {"scenarios", "selection", "run", "integrity"}:
                assert "enterprise-network-example" in page.read_text(encoding="utf-8")
                continue
            text = page.read_text(encoding="utf-8")
            for marker in ("enterprise-network-example", "easy/test", "paired_scenarios.py", "standard@1.0.0"):
                assert marker not in text, page


def test_fixture_stays_out_of_public_docs_and_downloads():
    assert (ROOT / "tests/fixtures/offline_orders/suite.yaml").is_file()
    assert not (ROOT / "examples/custom_resources/offline_orders").exists()
    pages = [DOCS / "sources.js", DOCS / "README.md", *ROOT.glob("README*.md")]
    pages.extend((DOCS / "content").rglob("*.md*"))
    for path in pages:
        text = path.read_text(encoding="utf-8").lower()
        for marker in ("offline_orders", "tests/fixtures/", "runs/orders", "订单", "order scenario"):
            assert marker not in text, path
    for lang in ("en", "zh"):
        guide = (DOCS / "content" / lang / "custom-resources.md").read_text(encoding="utf-8")
        for field in ("resource_source", "resource_root", "isolation.offline", "x-pivotbench", "frozen_resources"):
            assert field in guide


def test_local_collections_have_matching_chapters_in_both_languages(catalog):
    for item in catalog:
        if "sections" not in item:
            continue
        assert item["path"].startswith("/docs/collections/")
        folder = item["path"].removeprefix("/docs/")
        chapters = [name for group in item["sections"] for name in group["pages"]]
        assert chapters[0] == "index"
        assert len(chapters) == len(set(chapters))
        for lang in ("en", "zh"):
            directory = DOCS / "content" / lang / folder
            assert {path.stem for path in directory.glob("*.md*")} == set(chapters)

@pytest.mark.parametrize("lang", ["en", "zh"])
def test_public_examples_have_documented_scenarios_and_commands(lang):
    import ast
    import json

    docs = "\n".join(p.read_text(encoding="utf-8") for p in (DOCS / "content" / lang).rglob("*.md"))
    examples = ROOT / "examples"
    ids = set()

    def collect(data):
        if isinstance(data, dict):
            for key, value in data.items():
                if key in {"scenario_id", "source_scenario_id"}:
                    ids.add(value)
                collect(value)
        elif isinstance(data, list):
            for value in data:
                collect(value)

    for file in examples.rglob("*"):
        if file.suffix in {".yaml", ".yml"}:
            collect(yaml.safe_load(file.read_bytes()))
        elif file.suffix == ".jsonl":
            for line in file.read_bytes().splitlines():
                collect(json.loads(line))
            assert file.relative_to(ROOT).as_posix() in docs
        elif file.suffix == ".py":
            script = file.read_text(encoding="utf-8")
            if "__main__" in script:
                relative = file.relative_to(ROOT)
                module = ".".join(relative.with_suffix("").parts)
                assert relative.as_posix() in docs or f"python -m {module}" in docs
            for node in ast.walk(ast.parse(script)):
                if isinstance(node, ast.Compare) and "scenario_id" in ast.unparse(node.left):
                    ids.update(v.value for v in node.comparators
                               if isinstance(v, ast.Constant) and isinstance(v.value, str))
    assert ids
    for name in ids:
        assert re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", docs), name
    assert "examples/gateway-lab/" in docs


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_replay_reference_covers_both_input_formats(lang):
    page = (DOCS / "content" / lang / "replay.md").read_text(encoding="utf-8")
    for token in ("pivotbench-replay", "pivotbench-stream", "--episodes", "--input",
                  "scenario_id", "seed", "events", "kind", "end", "--suite", "--output-dir"):
        assert token in page, token
