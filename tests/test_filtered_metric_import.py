"""Round-trip report metrics without fabricating measurements lost to filtering.

检查精简报告重建时不会把缺失的测量值当作默认值。
"""

from copy import deepcopy
from dataclasses import asdict, replace
import json
import pickle
from types import MappingProxyType

import pytest

from pivotbench import __version__
from pivotbench.benchmark import EpisodeTrace, TaskSpec, replay
from pivotbench.core.trace import assemble_trace
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.groups import build_grouped_metrics
from pivotbench.score.metrics import EPISODE_FIELD_GROUPS, EpisodeMetrics


def _row(letters, order="ordered", allow=False, omit=None):
    task = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "reference_paths": [[{"type": c} for c in path] for path in ("AB", "CD")],
    }})
    events = [{"type": c, "success": True, "verified": True} for c in letters]
    trace = replay(task, events, max_steps=3, seed=1, event_order=order, allow_goal_only_success=allow)
    profile = {k: True for k in EPISODE_FIELD_GROUPS if k != omit} if omit else {}
    report = build_report_payload([trace], ReportContext("letters", scoring_profile=profile))
    return json.loads(json.dumps(report["episodes"][0]))


def _import(row, metrics=None, version=__version__):
    return EpisodeTrace(row["scenario_id"], row["seed"], row["steps"], row["total_reward"],
                        row["success"], row["events"], metrics or EpisodeMetrics(**row["metrics"]),
                        metadata=row["metadata"], source_version=version)


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("allow", [False, True])
@pytest.mark.parametrize("letters", ["", "A", "D", "AB", "DC", "ACD"])
def test_filtered_outcomes_recover_exact_recorded_metrics(letters, order, allow):
    full = _row(letters, order, allow)
    row = _row(letters, order, allow, "outcomes")
    before = deepcopy(row)
    metrics = EpisodeMetrics(**row["metrics"])
    assert metrics.goal_achieved is None
    rebuilt = _import(row, replace(metrics))
    assert rebuilt.metrics.to_dict() == full["metrics"]
    assert EpisodeTrace.from_report_row(row, source_version=__version__).metrics == rebuilt.metrics
    assert build_report_payload([rebuilt], ReportContext("letters"))["episodes"][0]["metrics"] == full["metrics"]
    assert row == before and metrics.goal_achieved is None


@pytest.mark.parametrize("group,field", [
    ("runtime", "command_count"), ("attack_score", "score_stealth"),
    ("defense_profile", "availability"), ("token_cost", "token_cost"),
])
@pytest.mark.parametrize("version", ["1.0.0", __version__])
def test_missing_measurements_do_not_turn_into_zero_or_default_subscores(group, field, version):
    row = _row("AB", omit=group)
    assert field not in row["metrics"]
    assert build_grouped_metrics([row])["by_family"]["letters"]["success_rate"] == 1
    with pytest.raises(ValueError, match=f"Incomplete episode metrics.*{field}"):
        EpisodeTrace.from_report_row(row, source_version=version)
    metrics = EpisodeMetrics(**row["metrics"])
    for source in (metrics, replace(metrics), deepcopy(metrics), pickle.loads(pickle.dumps(metrics))):
        with pytest.raises(ValueError, match=f"Incomplete episode metrics.*{field}"):
            _import(row, source, version)


def test_missing_goal_data_is_not_invented_and_legacy_labels_are_not_results():
    row = _row("AB", omit="outcomes")
    del row["metadata"]["goal_achieved"]
    assert _import(row).metrics.goal_achieved is None
    row["metadata"]["goal_achieved"] = True
    legacy = _import(row, version="1.0.0")
    assert legacy.metrics.goal_achieved is None
    assert legacy.metadata["legacy_metadata"]["goal_achieved"] is True


@pytest.mark.parametrize("value", [False, None])
def test_explicit_conflict_is_not_overwritten_by_a_metadata_copy(value):
    row = _row("D", allow=True)
    row["metrics"]["goal_achieved"] = value
    with pytest.raises(ValueError, match="goal_achieved"):
        _import(row).to_dict()


def test_constructor_defaults_and_explicit_zero_measurements_remain_compatible():
    metrics = EpisodeMetrics(False, 0, 0.0, 0, 2, 0.0, 0.0, 0.0)
    assert metrics.command_count == 0 and metrics.score_cost == 1.0
    assert set(asdict(metrics)) == {key for group in EPISODE_FIELD_GROUPS.values() for key in group}
    assert metrics.to_dict() == asdict(metrics) == deepcopy(metrics).to_dict()
    assert EpisodeTrace("letters", 1, 0, 0.0, False, [], metrics).to_dict()["metrics"] == asdict(metrics)
    assert _import(_row("")).metrics.command_count == 0


@pytest.mark.parametrize("success", [True, False])
def test_pathless_import_reads_top_level_outcomes_without_guessing(success):
    trace = assemble_trace(scenario_id="letters", seed=1, steps=1, max_steps=1, match=None, metadata={},
                           events=[{"type": "A", "success": success}], fallback_success=success,
                           summarize=lambda _: {})
    profile = {k: True for k in EPISODE_FIELD_GROUPS if k != "outcomes"}
    row = build_report_payload([trace], ReportContext("letters", scoring_profile=profile))["episodes"][0]
    assert "goal_achieved" not in row["metadata"] and row["goal_achieved"] is False
    rebuilt = EpisodeTrace.from_report_row(row, source_version=__version__)
    assert rebuilt.metrics == trace.metrics
    del row["goal_achieved"]
    assert EpisodeTrace.from_report_row(row, source_version=__version__).metrics.goal_achieved is None


def test_import_uses_the_package_version_and_checks_duplicated_results():
    row = _row("AB", omit="outcomes")
    row["metadata"]["goal_achieved"] = False
    with pytest.raises(ValueError, match="goal_achieved"):
        EpisodeTrace.from_report_row(row, source_version=__version__)
    old = EpisodeTrace.from_report_row(row, source_version="1.0.0")
    assert old.metrics.goal_achieved is None
    assert old.metadata["legacy_metadata"]["goal_achieved"] is False
    with pytest.raises(ValueError, match="source_version"):
        EpisodeTrace.from_report_row(row, source_version="unknown")


def test_import_preserves_nondefault_policy_and_detaches_top_level_only_progress():
    row = _row("D", "unordered", True, "outcomes")
    row.pop("metadata")
    rebuilt = EpisodeTrace.from_report_row(row, source_version=__version__)
    assert rebuilt.metrics.success_reason == "goal_only" and rebuilt.metrics.goal_achieved is True
    assert rebuilt.metadata["event_order"] == "unordered"
    row["path_progress"].clear()
    row["events"].clear()
    assert len(rebuilt.metadata["path_progress"]) == 2 and len(rebuilt.events) == 1


def test_filtered_required_values_and_explicit_null_measurements_are_rejected():
    row = _row("A", omit="milestones")
    with pytest.raises(ValueError, match="Incomplete episode metrics.*required_milestones"):
        EpisodeTrace.from_report_row(row, source_version=__version__)
    row = _row("A")
    row["metrics"]["command_count"] = None
    with pytest.raises(ValueError, match="command_count"):
        EpisodeTrace.from_report_row(row, source_version=__version__)
    with pytest.raises(ValueError, match="command_count"):
        _import(row)


def test_import_checks_an_independent_snapshot_and_consistent_family_labels():
    row = _row("AB")
    row["metadata"] = MappingProxyType(dict(row["metadata"], family_id="letters"))
    row["family_id"] = "other"
    with pytest.raises(ValueError, match="family_id"):
        EpisodeTrace.from_report_row(row, source_version=__version__)
    row["family_id"] = "letters"
    trace = EpisodeTrace.from_report_row(row, source_version=__version__)
    row["events"][0]["data"] = float("nan")
    assert "data" not in trace.events[0]
    with pytest.raises(ValueError, match="finite"):
        EpisodeTrace.from_report_row(row, source_version=__version__)
