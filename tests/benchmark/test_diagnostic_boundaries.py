"""Only a declared enterprise protocol selects domain-specific failure labels.

只有显式声明企业网络评测协议的任务才使用该领域的失败标签。
"""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.diagnostics.failure import generic_failure_summary
from pivotbench.eval.runners.trace import build_episode_trace
from pivotbench.report import ReportContext, build_report_payload, classify_failure, episode_failure_summary


@pytest.mark.parametrize(("labels", "expected"), [
    ([], "no_evidence"),
    (["reset"], "no_evidence"),
    (["deliver"], "no_progress"),
    (["register", "deliver"], "incomplete_path"),
    (["register", "collect"], None),
    (["register", "dispatch", "deliver"], None),
])
def test_portable_diagnostics_report_only_observable_progress(labels, expected):
    task = TaskSpec.from_dict({"scenario_id": "parcel", "validation": {"reference_paths": [
        [{"type": "register"}, {"type": "collect"}],
        [{"type": "register"}, {"type": "dispatch"}, {"type": "deliver"}],
    ]}})
    trace = replay(task, [{"type": name, "success": True} for name in labels], max_steps=4)
    assert trace.failure_summary["failure_mode"] == expected
    assert trace.failure_summary["blocked_or_failed_steps"] == 0
    report = build_report_payload([trace], ReportContext("demo", interface="replay"))
    assert report["failure_modes"]["by_mode"] == ({expected: 1} if expected else {})
    assert report["episodes"][0]["failure_summary"] == trace.failure_summary
    assert report["process_diagnostics"]["recovery_rate"] is None


def test_explicit_domain_diagnostics_keep_the_same_recovery_definition():
    assert classify_failure([], success=False) == "observation_misread"
    data = {"success": False, "events": [
        {"type": "test", "step": 2, "success": False, "failure_reason": "invalid_action"},
        {"type": "progress", "step": 4, "success": True, "credited": True},
    ], "metrics": {"milestones_completed": 1}}
    portable = generic_failure_summary(data)
    standard = episode_failure_summary(data)
    assert standard["failure_mode"] == "invalid_action"
    assert portable["failure_mode"] == "incomplete_path"
    assert standard == {**portable, "failure_mode": "invalid_action"}
    assert portable["first_failure_step"] == 2
    assert portable["recoveries"] == 1


@pytest.mark.parametrize(("protocol", "expected"), [
    (None, "no_progress"),
    ("custom", "no_progress"),
    ("standard", "invalid_action"),
])
def test_interactive_diagnostics_respect_protocol_and_do_not_invent_groups(protocol, expected):
    config = {"metadata": {"path_profile": "one", "split_family": "shipping"}}
    if protocol is not None:
        config["evaluation_protocol"] = {"name": protocol}
    env = SimpleNamespace(
        config=config,
        current_step=1,
        events=[{"step": 1, "type": "test", "success": False, "failure_reason": "invalid_action"}],
        scenario=SimpleNamespace(validation={}, token_budget=None),
    )
    trace = build_episode_trace(
        scenario_id="parcel", seed=7, env=env, total_reward=0, success=False,
        max_steps=3, wall_clock_seconds=0, fallback_command_count=1,
    )
    assert trace.failure_summary["failure_mode"] == expected
    # Consumers can rebuild the summary if a producer has not supplied one.
    # 记录提供方未给出摘要时，读取方可以重新计算。
    for episode in (trace, replace(trace, failure_summary=None)):
        report = build_report_payload([episode], ReportContext("test", interface="closed_action"))
        assert report["failure_modes"]["by_mode"] == {expected: 1}
        assert set(report["grouped_metrics"]) == {"by_family", "by_seed", "by_path_profile", "by_split_family"}
        assert report["grouped_metrics"]["by_path_profile"]["one"]["episodes"] == 1
