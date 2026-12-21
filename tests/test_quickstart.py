"""Check quickstart selection, fixed negative controls and guide coverage.

检查快速开始的套件选择、固定阴性对照和指南覆盖范围。
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import re
import subprocess

import pytest
import yaml

from examples.quickstart._lib import suite as quickstart
from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.eval.policy import StaticPolicy
from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode, run_rl_episode
from pivotbench.report.files import write_suite_reports
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import freeze_suite_instances, generate_instance_manifest, load_suite


ROOT = Path(__file__).resolve().parents[1]
SET = ROOT / "scenarios/enterprise-network-example"


def test_one_official_scenario_all_training_seeds(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    catalog = load_scenario_set(SET)
    original = load_suite(catalog.suite_path("easy/train"), scenario_set_root=catalog)
    selected = quickstart.quickstart_suite()
    [row] = selected.scenarios
    assert row.path == catalog.scenario_path("easy/train/easy_train_00")
    assert row in original.scenarios
    assert selected == replace(original, suite_id="quickstart", scenarios=(row,))
    assert selected.seeds == (42, 43, 44, 45, 46)
    assert selected.scenario_set_identity == {"scenario_set_id": "enterprise-network-example", "version": "1.0.0"}
    assert all(limit == 50 for _, _, limit in selected.iter_runs())

    expected = generate_instance_manifest(original)
    entries = [e for e in expected["instances"] if e["scenario_id"] == "easy_train_00"]
    actual = freeze_suite_instances(selected, tmp_path / "frozen")
    assert len(entries) == len(actual["instances"]) == 5
    for source, entry in zip(entries, actual["instances"]):
        assert source == {key: value for key, value in entry.items() if key != "path"}
        assert entry["evaluation_protocol"] == {
            "name": "standard", "version": "1.0.0", "strict_rl_action_semantics": False,
        }


def test_suite_drift_rejected(tmp_path, monkeypatch):
    config = yaml.safe_load((quickstart.HERE / "suite.yaml").read_bytes())
    config["seeds"] = [7]
    (tmp_path / "suite.yaml").write_text(yaml.safe_dump(config), encoding="utf8")
    monkeypatch.setattr(quickstart, "HERE", tmp_path)
    with pytest.raises(ValueError, match="no longer matches"):
        quickstart.quickstart_suite()


def _run_fixed_controls(directory: Path) -> None:
    """Use the fixed wait and echo controls only for regression tests.

    固定等待和回显操作只用于回归测试。
    """
    suite = quickstart.quickstart_suite()
    frozen = directory / "frozen"
    instances = freeze_suite_instances(suite, frozen)["instances"]
    tasks = [frozen / entry["path"] for entry in instances]
    for name in ("rl", "closed_action", "open_tool"):
        traces = []
        for task, entry in zip(tasks, instances):
            if name == "rl":
                with closing(RLBenchmark(task, execution_backend="symbolic")) as benchmark:
                    wait = benchmark.env.codec.indices_from_template({"type": "wait"})
                    trace = run_rl_episode(
                        benchmark, lambda observation, info: wait,
                        seed=entry["seed"], max_steps=entry["max_steps"],
                    )
            elif name == "closed_action":
                with closing(AgenticBenchmark(task, execution_backend="symbolic")) as benchmark:
                    index = benchmark.benchmark_actions.index({"type": "wait"})
                    trace = run_agentic_episode(
                        benchmark, StaticPolicy({"action_id": index}),
                        seed=entry["seed"], max_steps=entry["max_steps"],
                    )
            else:
                with closing(
                    OpenToolBenchmark(task, execution_backend="symbolic", allow_host_execution=False)
                ) as benchmark:
                    trace = run_open_tool_episode(
                        benchmark, StaticPolicy({"type": "shell", "cmd": "echo quickstart"}),
                        seed=entry["seed"], max_steps=entry["max_steps"],
                    )
            traces.append(trace)
        write_suite_reports(directory / name, traces, replace(suite, interface=name), input_files=tasks)


def test_fixed_negative_controls_same_frozen_task(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("The symbolic controls must not launch a process")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    _run_fixed_controls(tmp_path)
    manifest = yaml.safe_load((tmp_path / "frozen/manifest.yaml").read_bytes())
    expected = {entry["seed"]: entry for entry in manifest["instances"]}
    for name in ("rl", "closed_action", "open_tool"):
        folder = tmp_path / name
        report = json.loads((folder / "benchmark_report.json").read_bytes())
        assert (folder / "benchmark_report.md").is_file()
        assert len((folder / "episodes.jsonl").read_bytes().splitlines()) == 5
        assert report["interface"] == name and report["execution_backend"] == "symbolic"
        assert report["scenario_set"] == manifest["scenario_set"]
        assert report["scoring_profile"] == manifest["scoring_profile"]
        assert [e["seed"] for e in report["episodes"]] == list(expected)
        for episode in report["episodes"]:
            entry = expected[episode["seed"]]
            assert episode["scenario_id"] == "easy_train_00"
            assert episode["steps"] == 50
            assert not episode["success"] and episode["first_incomplete_stage"] == "discovery"
            meta = episode["metadata"]
            assert meta["evaluation_config_digest"] == entry["evaluation_config_digest"]
            assert meta["evaluation_protocol"] == entry["evaluation_protocol"]
            assert len(meta["required_event_stages"]) == 8
            assert len(set(meta["required_event_stages"])) == 4
            assert not any(event["credited"] for event in episode["events"])
            if name == "open_tool":
                assert episode["tool_stats"]["command_count"] == 50
                assert episode["tool_stats"]["tool_errors"] == 0
                assert all(e["success"] and e["type"] == "open_tool" for e in episode["events"])
            else:
                assert all(e["type"] == "wait" for e in episode["events"])


@pytest.mark.parametrize("lang,home", [("en", "README.md"), ("zh", "README.zh-CN.md")])
def test_four_settings_are_documented(lang, home):
    docs = ROOT / "docs/content" / lang
    readme = (ROOT / home).read_text(encoding="utf8")
    quickstart_text = (docs / "quickstart.md").read_text(encoding="utf8")
    assert "easy_train" not in readme
    site = "https://kbei.github.io/PivotBench/"
    home_url = site + ("zh-Hans/" if lang == "zh" else "")
    counterpart = "README.zh-CN.md" if lang == "en" else "README.md"
    links = set(re.findall(r'<a href="([^"]+)"', readme))
    # Markdown image sources stay relative. An image wrapped in a link has a separate destination.
    # Markdown 图片使用相对路径。图片外层链接的跳转地址单独处理。
    without_images = re.sub(r'!\[[^\]]*\]\([^)]+\)', '', readme)
    links.update(re.findall(r'\]\(([^)]+)\)', without_images))
    assert f'<a href="{counterpart}">' in readme
    assert {home_url, counterpart, home_url + "docs/quickstart/",
            home_url + "docs/collections/enterprise-network-example/example/"} <= links
    figures = re.findall(r'(?:src|srcset)="(docs/media/[^"]+)"', readme)
    assert figures == [
        f"docs/media/{figure}-{lang}{variant}.png"
        for figure in ("topology", "stages")
        for variant in ("-mobile", "")
    ]
    assert all((ROOT / figure).is_file() for figure in figures)
    for link in links - {counterpart}:
        if link.startswith(("https://github.com/", "https://www.star-history.com/")):
            continue
        assert link.startswith(home_url) and ".md" not in link
        assert ("zh-Hans/" in link) == (lang == "zh")
    install_text = (docs / "install.md").read_text(encoding="utf8")
    for text in (readme, quickstart_text, install_text):
        assert "Releases" in text
        assert "archive/refs/heads/main.zip" not in text
    assert "python examples/quickstart/rule.py" in readme
    assert "easy_train_00" in quickstart_text
    for detail in ("symbolic", "--backend docker", "execution_backend", "benchmark_report.md",
                   "collections/enterprise-network-example/resources.md", "safety.md"):
        assert detail in quickstart_text
    for command in [
        "python examples/quickstart/rule.py",
        "python examples/quickstart/train_ppo.py",
        "python examples/quickstart/eval_ppo.py",
        "python examples/quickstart/llm_closed_action.py",
        "python examples/quickstart/llm_open_tool.py",
    ]:
        assert command in quickstart_text
    for text in (readme, quickstart_text):
        for old in ["my-model", "ppo.npz", "quickstart/scenario.yaml", "compare.py", "comparison.md"]:
            assert old not in text
