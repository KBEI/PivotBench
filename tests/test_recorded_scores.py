"""Check recorded score inputs, numeric portability and external totals on letter logs.

用字母日志核对综合分、数值可移植性和外部计数的口径。
"""

from copy import deepcopy
from dataclasses import asdict, replace
from enum import IntEnum
import json

import pytest

from pivotbench import __version__
from pivotbench.benchmark import EpisodeTrace, TaskSpec, replay
from pivotbench.core.trace import with_weights
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.groups import build_grouped_metrics
from pivotbench.score.metrics import compute_episode_metrics, runtime_counts


def _trace(weights=None):
    task = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": [{"type": c} for c in "AB"],
    }})
    return replay(task, [{"type": c, "success": True, "verified": True} for c in "AB"],
                  max_steps=2, seed=0, weights=weights)


@pytest.mark.parametrize("change,field", [
    ({"score_efficiency": 1}, "score_efficiency"),
    ({"score_efficiency": 1, "attack_score": 100}, "score_efficiency"),
    ({"attack_score": 0}, "attack_score"),
    ({"score_cost": 0}, "attack_score"),
    ({"score_stealth": 0.5}, "attack_score"),
])
def test_check_the_original_score_before_import_regrouping_or_reweighting(change, field):
    trace = _trace()
    assert trace.metrics.attack_score == 90
    row = trace.to_dict()
    row["metrics"].update(change)
    original = deepcopy(row)
    modified = replace(trace, metrics=replace(trace.metrics, **change))
    for version in ("1.0.0", __version__):
        with pytest.raises(ValueError, match=field):
            EpisodeTrace.from_report_row(row, source_version=version)
        with pytest.raises(ValueError, match=field):
            replace(modified, source_version=version)
    with pytest.raises(ValueError, match=field):
        modified.to_dict()
    with pytest.raises(ValueError, match=field):
        build_grouped_metrics([row])
    with pytest.raises(ValueError, match=field):
        build_report_payload([modified], ReportContext("letters"))
    with pytest.raises(ValueError, match=field):
        with_weights(modified, {"success": 42})
    assert row == original


def test_original_weights_can_be_replaced_after_tolerating_roundoff():
    trace = _trace({"success": 150, "efficiency": 9})
    row = trace.to_dict()
    row["metrics"]["attack_score"] += 1e-13
    row["metrics"]["score_efficiency"] += 1e-15
    imported = EpisodeTrace.from_report_row(row, source_version=__version__)
    report = build_report_payload([imported], ReportContext("letters", attack_score_weights={"cost": 5}))
    assert report["aggregate"]["average_attack_score"] == 5
    assert imported.attack_score_weights["success"] == 150
    row["metrics"]["attack_score"] = 90
    with pytest.raises(ValueError, match="attack_score"):
        EpisodeTrace.from_report_row(row, source_version=__version__)


def test_roundoff_cannot_mask_a_whole_score_for_small_custom_weights():
    row = _trace({"success": 1e-18}).to_dict()
    row["metrics"]["attack_score"] = 0
    with pytest.raises(ValueError, match="attack_score"):
        build_grouped_metrics([row])


def test_filtered_score_uses_the_surviving_path_and_outcome_without_inventing_values():
    ctx = ReportContext("letters", scoring_profile={"attack_score": True})
    row = build_report_payload([_trace()], ctx)["episodes"][0]
    assert "success" not in row["metrics"] and "event_completion_rate" not in row["metrics"]
    row["metrics"]["attack_score"] = 0
    with pytest.raises(ValueError, match="attack_score"):
        build_grouped_metrics([row])
    compact = {"scenario_id": "letters", "metrics": {"attack_score": 24}, "attack_score_weights": {"cost": 42}}
    assert build_grouped_metrics([compact])["by_family"]["letters"]["average_attack_score"] == 24


def _metrics(**kwargs):
    return compute_episode_metrics(events=[{"type": "A", "step": 1, "success": True}], total_reward=0,
                                   steps=3, max_steps=3, success=True, **kwargs)


@pytest.mark.parametrize("totals,field", [
    ({"command_count": 3, "tool_error_count": 2}, "tool_error_count"),
    ({"command_count": 0, "tool_error_count": 1}, "tool_error_count"),
    ({"retry_count": -1}, "retry_count"),
    ({"retry_count": 4, "command_count": 3}, "retry_count"),
    ({"command_count": -1}, "command_count"),
    ({"tool_error_count": -1}, "tool_error_count"),
    ({"command_count": False}, "command_count"),
    ({"tool_error_count": 0.25}, "tool_error_count"),
    ({"retry_count": float("nan")}, "retry_count"),
])
def test_external_counters_cannot_create_impossible_rates(totals, field):
    with pytest.raises(ValueError, match=field):
        _metrics(**totals)
    with pytest.raises(ValueError, match=field):
        runtime_counts([{"type": "A", "success": True}], **totals)


def test_external_command_count_also_limits_retries_inferred_from_the_log():
    events = [{"type": "A", "success": True} for _ in range(3)]
    assert runtime_counts(events)["retry_count"] == 2
    with pytest.raises(ValueError, match="retry_count"):
        runtime_counts(events, command_count=1)


def test_plain_records_keep_their_denominator_and_late_totals_are_not_used():
    assert _metrics(command_count=3, tool_error_count=1).tool_error_rate == 1
    events = [{"type": "A", "step": n, "success": True} for n in (1, 2)]
    metrics = compute_episode_metrics(events=events, total_reward=0, steps=2, max_steps=1, success=True,
                                      command_count=3, tool_error_count=2)
    assert metrics.command_count == 1 and metrics.tool_error_rate == 0


class Count(IntEnum):
    ZERO = 0
    ONE = 1


class Duration(float):
    pass


def test_recorded_numbers_match_the_json_input_even_for_numeric_subclasses():
    metrics = _metrics(token_cost=Count.ZERO, wall_clock_seconds=Duration(0.44),
                       command_count=Count.ONE, tool_error_count=Count.ZERO)
    assert metrics == _metrics(token_cost=0, wall_clock_seconds=0.44, command_count=1, tool_error_count=0)
    raw = asdict(metrics)
    assert type(raw["token_cost"]) is type(raw["command_count"]) is type(raw["tool_error_count"]) is int
    assert type(raw["wall_clock_seconds"]) is float
    trace = EpisodeTrace("letters", 0, 3, Duration(0), True, [{"type": "A", "step": 1, "success": True}],
                         replace(metrics, total_reward=Duration(0)))
    row = build_report_payload([trace], ReportContext("letters"))["episodes"][0]
    assert type(row["total_reward"]) is float
    rebuilt = EpisodeTrace.from_report_row(json.loads(json.dumps(row)), source_version=__version__)
    assert rebuilt.metrics == metrics


@pytest.mark.parametrize("key,bad", [
    ("token_cost", True), ("token_cost", Duration(2)), ("token_cost", -1),
    ("wall_clock_seconds", False), ("wall_clock_seconds", Duration(float("inf"))),
    ("wall_clock_seconds", Duration(-0.1)),
])
def test_invalid_numbers_fail_before_scoring(key, bad):
    with pytest.raises(ValueError, match=key):
        _metrics(**{key: bad})


@pytest.mark.parametrize("writer", ["1.0.1", "1.1.0.dev0", __version__])
def test_import_draft_and_current_reports_without_changing_the_schema(writer):
    task = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": [{"type": c} for c in "AB"],
    }})
    log = [{"type": c, "success": True, "verified": True} for c in "BA"]
    trace = replay(task, log, max_steps=2, seed=0, event_order="unordered")
    report = build_report_payload([trace], ReportContext("letters"))
    assert report["package_version"] == __version__
    assert report["report_schema_version"] == "1.0.1"
    row, = report["episodes"]
    restored = EpisodeTrace.from_report_row(row, source_version=writer)
    assert restored.success and restored.metrics == trace.metrics
    assert restored.metadata["event_order"] == "unordered"
    with pytest.raises(ValueError, match="source_version"):
        EpisodeTrace.from_report_row(row, source_version="9.9.9")
