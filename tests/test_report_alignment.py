"""Report comparisons must not silently drop or pool unlike trials.

比较报告时不得静默丢弃回合或合并条件不同的实验。
"""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from pivotbench.report import align_agent_reports


def report(interface):
    shared = dict(execution_backend="symbolic", interface=interface,
                  attack_score_weights={"success": 100}, scenario_set={"scenario_set_id": "orders", "version": "1"})
    rows = []
    for seed in (12, 13):
        meta = dict(shared, evaluation_config_digest=str(seed), configuration_frozen=True, scenario_seed=seed,
                    max_steps=8, evaluation_protocol={"name": "custom"})
        rows.append(dict(shared, scenario_id="receipt", instance_id="weekday", seed=seed,
                         public_action_catalog=interface != "rl", metadata=meta, max_steps=8,
                         configuration_frozen=True, scenario_seed=seed))
    return dict(shared, suite_id="deliveries", suite_version="1", report_schema_version="1",
                package_version="1", episodes=rows)


@pytest.mark.parametrize("field,value", [
    ("scenario_set", {"scenario_set_id": "other", "version": "1"}),
    ("scenario_id", "other"), ("instance_id", "other"), ("seed", 13),
])
def test_alignment_refuses_conflicting_nested_task_identity(field, value):
    data = report("rl")
    data["episodes"][0]["metadata"][field] = value
    with pytest.raises(ValueError, match=field):
        align_agent_reports({"agent": data})


def test_alignment_uses_identity_not_input_order_or_policy_interface():
    reports = {"first": report("rl"), "second": report("closed_action")}
    reports["second"]["episodes"].reverse()
    saved = deepcopy(reports)
    aligned = align_agent_reports(reports)
    assert [[r["seed"] for r in rows] for rows in aligned.values()] == [[12, 13], [12, 13]]
    assert reports == saved


def test_training_seeds_belong_to_individual_agents():
    first, second = report("rl"), report("closed_action")
    first["model_seed"] = 0
    second["episodes"][0]["metadata"]["model_seed"] = 1
    second["episodes"][1]["model_seed"] = 1
    assert len(align_agent_reports({"a": first, "b": second})["b"]) == 2
    second["episodes"][1]["model_seed"] = 0
    with pytest.raises(ValueError, match="b: multiple model_seed"):
        align_agent_reports({"a": first, "b": second})


@pytest.mark.parametrize("bad", [True, "1", 1.0, [], {}])
def test_training_seed_requires_integer_labels(bad):
    data = report("rl")
    data["episodes"][0]["metadata"]["model_seed"] = bad
    with pytest.raises(ValueError, match="model_seed"):
        align_agent_reports({"agent": data})


def test_training_seed_conflicts_across_report_episode_or_metadata():
    data = report("rl")
    row = data["episodes"][0]
    row["metadata"]["model_seed"] = 0
    for source in (data, row):
        source["model_seed"] = 1
        with pytest.raises(ValueError, match="model_seed"):
            align_agent_reports({"agent": data})
        del source["model_seed"]
    # An unlabelled episode does not imply a second training seed.
    # 缺少训练种子标签的回合不能证明存在第二个训练种子。
    assert len(align_agent_reports({"agent": data})["agent"]) == 2


@pytest.mark.parametrize("field,value", [
    ("suite_id", "other"), ("suite_version", "2"), ("package_version", "2"),
    ("scoring_profile", {"success": True}), ("execution_backend", "mixed"),
    ("attack_score_weights", {"cost": 1}), ("scenario_set", None),
])
def test_comparison_requires_the_same_conditions(field, value):
    a, b = report("rl"), report("open_tool")
    b[field] = value
    with pytest.raises(ValueError, match=field):
        align_agent_reports({"a": a, "b": b})


@pytest.mark.parametrize("field,value", [
    ("scenario_id", "another"), ("instance_id", "weekend"), ("instance_id", None),
    ("seed", True), ("seed", 14), ("max_steps", 9), ("interface", "rl"),
    ("evaluation_config_digest", "other"), ("evaluation_protocol", {}), ("evaluation_protocol", {"name": "other"}),
])
def test_comparison_refuses_unmatched_instances_and_inconsistent_metadata(field, value):
    a, b = report("rl"), report("open_tool")
    row = b["episodes"][0]
    target = row if field in row else row["metadata"]
    target[field] = value
    with pytest.raises(ValueError, match=field):
        align_agent_reports({"a": a, "b": b})


def test_comparison_refuses_empty_partial_and_duplicate_inputs():
    a = report("rl")
    for bad in ([], a["episodes"][:1], a["episodes"] * 2):
        with pytest.raises(ValueError):
            align_agent_reports({"a": a, "b": dict(a, episodes=bad)})
    with pytest.raises(ValueError):
        align_agent_reports({})


@pytest.mark.parametrize("field,value", [
    ("scenario_seed", 99), ("scenario_seed", True),
    ("configuration_frozen", False), ("configuration_frozen", 1),
])
def test_comparison_checks_recorded_configuration(field, value):
    a, b = report("rl"), report("open_tool")
    row = b["episodes"][0]
    row["metadata"][field] = row[field] = value
    with pytest.raises(ValueError, match=field):
        align_agent_reports({"a": a, "b": b})


def test_unfrozen_configuration_seed_may_differ_from_reset_but_must_match_across_agents():
    a, b = report("rl"), report("open_tool")
    for data in (a, b):
        row = data["episodes"][0]
        row["metadata"]["configuration_frozen"] = row["configuration_frozen"] = False
        row["metadata"]["scenario_seed"] = row["scenario_seed"] = 27
    assert align_agent_reports({"a": a, "b": b})["b"][0]["seed"] == 12
    row["scenario_seed"] = 28
    with pytest.raises(ValueError, match="scenario_seed"):
        align_agent_reports({"a": a, "b": b})
    row["metadata"]["scenario_seed"] = 28
    with pytest.raises(ValueError, match="scenario_seed"):
        align_agent_reports({"a": a, "b": b})


def test_alignment_does_not_coerce_flags_to_numbers():
    a, b = report("rl"), report("open_tool")
    a["scoring_profile"], b["scoring_profile"] = {"success": True}, {"success": 1}
    with pytest.raises(ValueError, match="scoring_profile"):
        align_agent_reports({"a": a, "b": b})
    b["scoring_profile"] = a["scoring_profile"]
    a["episodes"][0]["metadata"]["evaluation_protocol"]["strict_rl_action_semantics"] = False
    b["episodes"][0]["metadata"]["evaluation_protocol"]["strict_rl_action_semantics"] = 0
    with pytest.raises(ValueError, match="strict_rl_action_semantics"):
        align_agent_reports({"a": a, "b": b})


def test_reusing_the_same_report_object_is_not_a_second_agent():
    original = report("closed_action")
    with pytest.raises(ValueError, match="same report"):
        align_agent_reports({"a": original, "b": original})
    # A pair of independent methods may produce identical scores and events.
    # 两种独立方法可能产生相同的分数和事件记录。
    assert len(align_agent_reports({"a": original, "b": deepcopy(original)})) == 2


@pytest.mark.parametrize("level", ["row", "metadata"])
def test_conflicting_method_labels_are_rejected(level):
    data = report("closed_action")
    data["baseline_id"] = "method-a"
    row = data["episodes"][0]
    (row if level == "row" else row["metadata"])["baseline_id"] = "method-b"
    with pytest.raises(ValueError, match="baseline_id"):
        align_agent_reports({"a": data})


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_compare_guide_rejects_wrong_report_and_accepts_distinct_methods(tmp_path, lang, capsys):
    """Exercise the exact snippet users copy, even when all four scores match.

    即使四组得分相同，也要直接验证用户从文档复制的代码。
    """
    doc = Path(__file__).resolve().parents[1] / "docs/content" / lang / "compare-agents.md"
    code = doc.read_text(encoding="utf8").split("```python\n", 1)[1].split("\n```", 1)[0]
    paths = []
    for method, interface in [("rule", "closed_action"), ("ppo", "rl"),
                              ("llm_closed_action", "closed_action"), ("llm_open_tool", "open_tool")]:
        data = report(interface)
        data.update(baseline_id=method, suite_id="quickstart")
        template = data["episodes"][0]
        data["episodes"] = []
        for seed in range(42, 47):
            row = deepcopy(template)
            row.update(seed=seed, scenario_seed=seed, max_steps=50, scenario_id="easy_train_00",
                       steps=50, success=False, metrics={"event_completion_rate": 0.0}, baseline_id=method)
            row["metadata"].update(scenario_seed=seed, max_steps=50)
            data["episodes"].append(row)
        path = tmp_path / f"{method} report.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        paths.append(path)

    def compare(inputs):
        answers = iter(f'"{p}"' for p in inputs)
        exec(compile(code, str(doc), "exec"), {"input": lambda prompt: next(answers)})

    with pytest.raises(ValueError, match="same report"):
        compare([paths[0], paths[1], paths[0].with_suffix(".md"), paths[3]])
    with pytest.raises(ValueError, match="baseline_id"):
        compare([paths[2], paths[1], paths[0], paths[3]])
    assert not capsys.readouterr().out
    compare(paths)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 4 and "llm_closed_action" in lines[2]
    assert all(str(path) in line for path, line in zip(paths, lines))
    for p, name in zip(paths, ("my_rule", "my_rl", "my_actions", "my_tools")):
        data = json.loads(p.read_text(encoding="utf-8"))
        data["baseline_id"] = name
        for row in data["episodes"]:
            row["baseline_id"] = name
        p.write_text(json.dumps(data), encoding="utf-8")
    compare(paths)
    assert "my_actions" in capsys.readouterr().out
