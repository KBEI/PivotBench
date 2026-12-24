"""Recorded metrics must stay meaningful through import, regrouping and explicit repair.

导入、汇总和明确补录指标时要保留正确的数值范围及缺失状态。
"""

from copy import deepcopy
from dataclasses import asdict, replace
import json
import pickle

import pytest

from pivotbench import __version__
from pivotbench.benchmark import EpisodeTrace, TaskSpec, replay
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.groups import build_grouped_metrics
from pivotbench.score.metrics import EpisodeMetrics


def _trace(weights=None):
    task = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": [{"type": c} for c in "AB"],
    }})
    return replay(task, [{"type": c, "success": True, "verified": True} for c in "AB"],
                  seed=1, max_steps=3, weights=weights)


@pytest.mark.parametrize("key,bad", [
    ("retry_count", True), ("command_count", -4), ("tool_error_count", 0.0), ("token_cost", "3"),
    ("score_efficiency", 2), ("score_stealth", -0.1), ("score_cost", False), ("attack_score", 101),
    ("invalid_action_rate", 404), ("noisy_action_rate", -1), ("detection_event_rate", True),
    ("tool_error_rate", -0.01), ("detection_rate", 1.1), ("attack_disruption_rate", 1.3),
    ("recovery_success", "0.5"), ("false_positive_rate", -0.1), ("availability", 1.5),
    ("response_latency", -0.01), ("wall_clock_seconds", -1),
])
def test_offline_metric_limits_are_shared_by_import_and_regrouping(key, bad):
    trace = _trace()
    row = trace.to_dict()
    row["metrics"][key] = bad
    for version in ("1.0.0", __version__):
        with pytest.raises(ValueError, match=key):
            EpisodeTrace.from_report_row(row, source_version=version)
        with pytest.raises(ValueError, match=key):
            replace(trace, source_version=version, metrics=EpisodeMetrics(**row["metrics"]))
    with pytest.raises(ValueError, match=key):
        build_grouped_metrics([row])


@pytest.mark.parametrize("limit", [0, 5, 150])
def test_custom_score_bounds_follow_recorded_weights_and_reward_may_be_negative(limit):
    row = _trace({"success": limit}).to_dict()
    row["total_reward"] = row["metrics"]["total_reward"] = -1
    imported = EpisodeTrace.from_report_row(row, source_version=__version__)
    assert imported.total_reward == -1
    republished = build_report_payload([imported], ReportContext("letters"))
    assert republished["episodes"][0]["metrics"]["attack_score"] == limit
    row["metrics"]["attack_score"] = limit + 1
    with pytest.raises(ValueError, match="attack_score"):
        EpisodeTrace.from_report_row(row, source_version=__version__)


@pytest.mark.parametrize("value", [float("inf"), float("nan"), 10**400])
def test_nonfinite_or_unaggregatable_measurements_are_rejected_in_object_import(value):
    trace = _trace()
    with pytest.raises(ValueError, match="wall_clock_seconds"):
        replace(trace, source_version=__version__, metrics=replace(trace.metrics, wall_clock_seconds=value))


def test_explicit_default_measurements_can_be_restored_without_filling_other_gaps():
    trace = _trace()
    raw = trace.metrics.to_dict()
    assert raw.pop("retry_count") == 0 and raw.pop("score_cost") == 1.0
    metrics = EpisodeMetrics(**raw)
    for partial in (metrics, replace(metrics), deepcopy(metrics), pickle.loads(pickle.dumps(metrics))):
        with pytest.raises(ValueError, match="retry_count"):
            replace(trace, source_version=__version__, metrics=partial)
        restored_count = replace(partial, retry_count=0)
        with pytest.raises(ValueError, match="score_cost") as err:
            replace(trace, source_version=__version__, metrics=restored_count)
        assert "retry_count" not in str(err.value)
        complete = replace(restored_count, score_cost=1.0)
        result = replace(trace, source_version=__version__, metrics=complete)
        assert result.metrics.to_dict() == trace.metrics.to_dict()
        # Exposed dictionaries contain ordinary JSON numbers, never provenance markers.
        # 导出的字典只保留普通 JSON 数值。
        encoded = asdict(partial)
        assert type(encoded["retry_count"]) is int and type(encoded["score_cost"]) is float
        assert json.loads(json.dumps(encoded)) == partial.to_dict()


def test_explicit_zero_must_still_have_the_correct_type():
    trace = _trace()
    raw = trace.metrics.to_dict()
    raw.pop("retry_count")
    metrics = replace(EpisodeMetrics(**raw), retry_count=False)
    with pytest.raises(ValueError, match="retry_count"):
        replace(trace, metrics=metrics, source_version=__version__)
