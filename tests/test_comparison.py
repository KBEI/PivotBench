"""Cross-suite scoring from portable report records, without a runtime backend.

直接读取可移植的报告记录进行跨套件比较，无需启动执行后端。
"""

import json

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.diagnostics.comparison import compare_suites
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.groups import build_degradation_summary
from pivotbench.report.progress import common_event_delta


def _episode(name="task_00", ids="AB", count=1, **extra):
    return {
        "scenario_id": name, "seed": 42, "comparison_path_id": "ref",
        "path_progress": {"ref": {"required_event_ids": list(ids), "completed": count}},
        **extra,
    }


@pytest.mark.parametrize("other", [None, {"scenario_set_id": "B", "version": "1"},
                                   {"scenario_set_id": "A", "version": "1.1"}])
def test_cross_set_identity_requires_explicit_pairing(other):
    origin = {"scenario_set_id": "A", "version": "1"}
    left = {"scenario_set": origin, "episodes": [_episode()]}
    right = {"scenario_set": other, "episodes": [_episode()]}
    assert compare_suites(left, left)["n_pairs"] == 1
    for strict in (True, False):
        with pytest.raises(ValueError, match="pair_id"):
            compare_suites(left, right, strict=strict)
    with pytest.raises(ValueError, match="pair_id"):
        compare_suites([_episode(scenario_set=origin)], [_episode(scenario_set=other)])
    for side in (left, right):
        side["episodes"][0]["pair_id"] = "shared"
    assert compare_suites(left, right)["n_pairs"] == 1


def test_scenario_set_in_metadata_requires_the_same_explicit_pairing_as_a_report():
    origin = {"scenario_set_id": "A", "version": "1"}
    row = _episode(metadata={"scenario_set": origin})
    assert compare_suites([row], [_episode(scenario_set=origin)])["n_pairs"] == 1
    with pytest.raises(ValueError, match="pair_id"):
        compare_suites([row], [_episode()])
    with pytest.raises(ValueError, match="scenario_set"):
        compare_suites({"scenario_set": dict(origin, version="2"), "episodes": [row]}, [row])
    assert compare_suites([dict(row, pair_id="both")], [_episode(pair_id="both")])["n_pairs"] == 1


@pytest.mark.parametrize("origin", [{}, {"scenario_set_id": "A", "version": True}, "A"])
def test_malformed_origins_do_not_make_a_pair(origin):
    rows = [_episode(scenario_set=origin)]
    with pytest.raises(ValueError, match="scenario_set"):
        compare_suites(rows, rows)


def test_explicit_pairing_does_not_override_inconsistent_records():
    with pytest.raises(ValueError, match="seed"):
        compare_suites([_episode("parcel:seed_43", pair_id="x")], [_episode(pair_id="x")])
    row = _episode(metadata={"path_progress": _episode(count=True)["path_progress"]})
    with pytest.raises(ValueError, match="path_progress"):
        compare_suites([row], [row])


def test_pair_by_metadata_and_average_per_episode_without_pooling_events():
    left = [_episode("parcel_00", "ABC", 2, metadata={"pair_id": "parcel_00"}),
            _episode("parcel_01", "DE", 0, metadata={"pair_id": "parcel_01"})]
    right = [_episode("delivery_50", "D", 1, metadata={"pair_id": "parcel_01"}),
             _episode("delivery_51", "XAB", 2, metadata={"pair_id": "parcel_00"})]
    result = compare_suites(iter(left), reversed(right))
    assert result == compare_suites(left, right)
    assert result["n_pairs"] == 2
    assert [p["pair_id"] for p in result["pairs"]] == ["parcel_00", "parcel_01"]
    assert [p["n_common_events"] for p in result["pairs"]] == [2, 1]
    assert [p["delta_common_completion"] for p in result["pairs"]] == [-0.5, 1]
    assert result["canonical_common_completion"] == 0.5
    assert result["variant_common_completion"] == 0.75
    assert result["delta_common_completion"] == 0.25
    assert result["unmatched_canonical"] == result["unmatched_variant"] == []
    assert json.loads(json.dumps(result)) == result


def test_real_reports_use_the_designated_path_even_when_another_path_wins():
    spec = TaskSpec.from_dict({
        "scenario_id": "parcel",
        "validation": {
            "comparison_path_id": "ref",
            "reference_paths": [
                {"path_id": name, "required_events": [{"type": t, "event_id": t} for t in labels]}
                for name, labels in (("ref", "AB"), ("other", "AC"))
            ],
        },
    })

    def report(name, labels):
        trace = replay(spec, [{"type": t, "success": True} for t in labels], seed=7, max_steps=2)
        return build_report_payload([trace], ReportContext(suite_id=name, interface="replay"))

    left, right = report("canonical", "AB"), report("variant", "AC")
    assert right["episodes"][0]["selected_path_id"] == "other"
    delta = common_event_delta(left["episodes"][0], right["episodes"][0])
    assert compare_suites(left, right)["delta_common_completion"] == delta == -0.5


def test_model_and_evaluation_seeds_disambiguate_repeated_pair_ids():
    keys = [(0, 42), (0, 43), (1, 42)]
    left = [_episode("parcel", pair_id="pair", seed=s, model_seed=m) for m, s in keys]
    right = [_episode("delivery", seed=s, metadata={"canonical_pair_id": "pair", "model_seed": m})
             for m, s in reversed(keys)]
    result = compare_suites(left, right)
    assert [(p["model_seed"], p["seed"]) for p in result["pairs"]] == keys
    assert compare_suites({"model_seed": 0, "episodes": [_episode()]},
                          [_episode(model_seed=0)])["n_pairs"] == 1


@pytest.mark.parametrize(("left", "right"), [
    (_episode("parcel_01"), _episode("invoice_01")),
    (_episode("parcel:seed_42"), _episode("parcel")),
    (_episode("parcel:seed_42"), _episode("library:seed_42")),
    (_episode("parcel", instance_id="01"), _episode("library", instance_id="01")),
    (_episode("parcel", instance_id="a_01"), _episode("parcel", instance_id="b_01")),
    (_episode("parcel"), _episode("parcel", instance_id="parcel")),
    (_episode("parcel"), _episode(None, instance_id="parcel")),
    (_episode("parcel"), _episode("library", pair_id="parcel")),
])
def test_different_identities_never_match_implicitly(left, right):
    with pytest.raises(ValueError, match="Unmatched"):
        compare_suites([left], [right])
    with pytest.raises(ValueError, match="No matched"):
        compare_suites([left], [right], strict=False)


def test_matching_literal_identifiers_remain_distinct_even_with_shared_numbers():
    rows = [_episode("parcel_01"), _episode("invoice_01"), _episode("parcel_01", instance_id="copy_01"),
            _episode("parcel_01", instance_id="copy_02"), _episode(None, instance_id="copy_01")]
    result = compare_suites(rows, reversed(rows))
    assert result["n_pairs"] == 5
    assert {(p.get("scenario_id"), p.get("instance_id")) for p in result["pairs"]} == {
        (row.get("scenario_id"), row.get("instance_id")) for row in rows
    }


def test_partial_coverage_requires_opt_in_and_exposes_both_unmatched_sets():
    left = [_episode(), _episode(seed=99)]
    right = [_episode(), _episode("missing")]
    with pytest.raises(ValueError, match="Unmatched"):
        compare_suites(left, right)
    result = compare_suites(left, right, strict=False)
    assert result["n_pairs"] == 1
    assert result["unmatched_canonical"] == [{"model_seed": None, "scenario_id": "task_00", "seed": 99}]
    assert result["unmatched_variant"] == [{"model_seed": None, "scenario_id": "missing", "seed": 42}]
    with pytest.raises(ValueError, match="No matched"):
        compare_suites(left[1:], right[1:], strict=False)


@pytest.mark.parametrize("bad", [
    {}, [], [_episode(), _episode()],
    [_episode(pair_id="same"), _episode("other_00", metadata={"pair_id": "same"})],
    [_episode(seed=None)], [_episode(seed=True)], [_episode(model_seed="0")],
    [_episode(scenario_id=None)], [_episode(pair_id="")], [_episode(pair_id=False)],
    [_episode(pair_id="one", canonical_pair_id="two")], [_episode(metadata={"seed": 99})],
    [_episode("test_00:seed_43")], [_episode(difficulty="hard")],
    [_episode(instance_id="test_01")], [_episode(instance_id="test_00:seed_0")],
    {"model_seed": 4, "episodes": [_episode(model_seed=5)]},
    {"episodes": [_episode(method="a"), _episode("test_01", method="b")]},
    [_episode(comparison_path_id=None)], [_episode(ids="XY")],
    [_episode(ids="AA")], [_episode(count=3)], [_episode(count=True)], [_episode(ids=["A", 5])],
    [_episode(path_progress={"ref": {"required_event_ids": "AB", "completed": 1}})],
])
def test_invalid_comparisons_fail_even_when_partial_coverage_is_allowed(bad):
    with pytest.raises(ValueError):
        compare_suites([_episode()], bad, strict=False)


def _point(kind, *, name="parcel_01", seed=7, completion=1.0, steps=3, **extra):
    return {
        "scenario_id": name, "family_id": "delivery", "instance_kind": kind, "seed": seed,
        "success": completion == 1.0, "metrics": {"event_completion_rate": completion},
        "steps": steps, **extra,
    }


@pytest.mark.parametrize("other", [
    None, {"scenario_set_id": "receipts", "version": "2"}, {"scenario_set_id": "orders", "version": "1"},
])
def test_degradation_requires_explicit_cross_source_pairing(other):
    origin = {"scenario_set_id": "receipts", "version": "1"}
    left = _point("canonical", metadata={"scenario_set": origin})
    right = _point("perturbed", completion=0.25)
    if other is not None:
        right["scenario_set"] = other
    with pytest.raises(ValueError, match="pair_id"):
        build_degradation_summary([right, left])
    paired = [dict(left, pair_id="receipt"), dict(right, canonical_pair_id="receipt")]
    gap = build_degradation_summary(paired)["degradation_gap"]
    assert gap["n_pairs"] == 1 and gap["event_completion_gap"] == 0.75


def test_degradation_rejects_inconsistent_sources_even_with_explicit_pairs():
    origin = {"scenario_set_id": "receipts", "version": "1"}
    left = _point("canonical", pair_id="receipt", scenario_set=origin)
    right = _point("perturbed", pair_id="receipt", scenario_set=dict(origin, version="2"))
    with pytest.raises(ValueError, match="scenario_set"):
        build_degradation_summary([left, dict(right, metadata={"scenario_set": origin})])
    with pytest.raises(ValueError, match="scenario_set"):
        build_degradation_summary([left, dict(right, scenario_set=dict(origin, version=False))])


def test_report_rejects_implicit_cross_version_gap_and_preserves_valid_pairs():
    def trace(kind, version):
        task = TaskSpec.from_dict({
            "scenario_id": "receipt", "validation": {"required_events": [{"type": "done"}]},
            "metadata": {"instance_kind": kind, "scenario_set": {"scenario_set_id": "orders", "version": version}},
        })
        log = [{"type": "done", "success": True}] if kind == "canonical" else []
        return replay(task, log, seed=1, max_steps=2)

    context = ReportContext("test")
    canonical = trace("canonical", "1")
    with pytest.raises(ValueError, match="pair_id"):
        build_report_payload([canonical, trace("perturbed", "2")], context)
    report = build_report_payload([canonical, trace("perturbed", "1")], context)
    assert report["degradation"]["degradation_gap"]["n_pairs"] == 1
    assert report["degradation"]["success_drop"] == 1.0


@pytest.mark.parametrize("variant", [
    [],
    [_point("perturbed", name="invoice_01")],
    [_point("perturbed", family_id="unrelated")],
    [_point("perturbed", seed=42)],
    [_point("perturbed", seed=None)],
    [_point("perturbed", model_seed=2)],
    [_point("perturbed", difficulty="different")],
    [_point("perturbed", pair_id="parcel_01")],
])
def test_missing_or_unrelated_variants_do_not_imply_a_drop(variant):
    summary = build_degradation_summary([_point("canonical"), *variant])
    assert summary["success_drop"] is summary["milestone_drop"] is summary["step_increase"] is None
    gap = summary["degradation_gap"]
    assert gap["n_pairs"] == 0
    assert gap["success_rate_gap"] is gap["event_completion_gap"] is gap["step_increase"] is None
    assert gap["unmatched_canonical"] == 1
    assert gap["unmatched_perturbed"] == len(variant)


def test_degradation_uses_only_complete_pairs_but_preserves_all_curve_points():
    points = [
        _point("canonical", pair_id="shared"),
        _point("perturbed", name="other", metadata={"pair_id": "shared"}, completion=0.5, steps=5),
        _point("canonical", seed=8),
        _point("perturbed", seed=8),
        _point("canonical", seed=9, completion=0.0, steps=10),
        _point("perturbed", seed=10),
        _point("seed_variant"),
    ]
    summary = build_degradation_summary(points)
    assert len(summary["perturbation_curve"]) == len(points)
    assert summary["degradation_gap"] == {
        "has_canonical": True, "has_perturbed": True, "n_pairs": 2,
        "unmatched_canonical": 1, "unmatched_perturbed": 1,
        "success_rate_gap": 0.5, "event_completion_gap": 0.25, "step_increase": 1,
    }
    for duplicate in points[:2]:
        with pytest.raises(ValueError, match="Duplicate"):
            build_degradation_summary([*points, duplicate])
