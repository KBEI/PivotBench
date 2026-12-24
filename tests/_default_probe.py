"""Collect deterministic default scores from one checkout in a fresh interpreter.

在独立进程中用固定字母日志采集一个版本的默认计分结果。
"""

from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys


POLICY = {"event_order", "allow_goal_only_success"}
OUTCOMES = {"goal_achieved", "path_completed", "success_reason"}
RATES = {"goal_only_success_rate", "path_completion_rate"}


def _common(value, path=()):
    # Only remove additions at known schema locations. Keep arbitrary event payloads.
    # 仅排除已知位置的新增字段，保留原始事件中同名的自定义数据。
    if isinstance(value, dict):
        skip = ()
        if path in ((), ("metadata",)):
            skip = POLICY | OUTCOMES
        elif path == ("metrics",):
            skip = OUTCOMES
        elif path[:-1] in (("path_progress",), ("metadata", "path_progress")):
            skip = {"goal_position", "credited_indices", "missing_event_ids"}
        elif path == ("aggregate",) or (len(path) == 3 and path[0] == "grouped_metrics"):
            skip = RATES
        elif path == ("event_completion",):
            skip = POLICY
        return {k: _common(v, (*path, k)) for k, v in value.items() if k not in skip}
    if isinstance(value, (list, tuple)):
        return [_common(v, () if path == ("episodes",) else path) for v in value]
    # Means and standard deviations can differ in the last bits between interpreters.
    return round(value, 10) if isinstance(value, float) else value


def _digest(value):
    data = json.dumps(_common(value), allow_nan=False, sort_keys=True, separators=(",", ":"))
    return sha256(data.encode()).hexdigest()


def _event(label):
    return {"type": label, "success": True, "verified": True}


def _logs():
    for size in range(5):
        for labels in product("ABCD", repeat=size):
            yield [_event(c) for c in labels], 4

    # Five schedules, five edited positions, ten evidence variants, two budgets.
    # 用固定组合覆盖同一步记录、跳步、重置、缺失标记和预算截断。
    schedules = [
        ("AABCD", [1, 1, 2, 3, 4]), ("CAABD", [1, 2, 2, 4, 4]), ("ABCXD", [1, 2, 3, 4, 6]),
        ("BDDXC", [1, 2, 2, 3, 5]), ("ACBDC", [1, 1, 3, 4, 5]),
    ]
    variants = [
        {"verified": False}, {"blocked": True}, {"success": False}, {"failure_reason": "incomplete"},
        {"trusted": False}, {"verification_status": "pending"}, {"scoring_eligible": False},
        {"verified": None}, {"success": None}, {"verified": None, "success": None},
    ]
    for labels, steps in schedules:
        for position, fields, budget in product(range(len(labels)), variants, (steps[-1] - 1, steps[-1])):
            log = [dict(_event(c), step=step) for c, step in zip(labels, steps)]
            for key, value in fields.items():
                if value is None:
                    del log[position][key]
                else:
                    log[position][key] = value
            if position % 2:
                log.insert(0, {"type": "reset", "step": 0})
            yield log, budget


def _replays(legacy):
    from pivotbench.benchmark import TaskSpec, replay
    from pivotbench.report import ReportContext, build_report_payload

    results = {}
    for names in (("ABCD",), ("AABD",), ("ACD", "BD"), ("AAB", "DC"), ("AB", "CA", "BDD")):
        group = "/".join(names)
        paths = [{"path_id": f"p{i}", "required_events": [
            {"type": c, "event_id": f"{c}{j}", "semantic_stage": "S" if j == 0 else "T"}
            for j, c in enumerate(name)
        ]} for i, name in enumerate(names)]
        validation = {"reference_paths": paths}
        task = TaskSpec.from_dict({"scenario_id": "letters", "validation": validation})
        # Ordinary reference paths are portable across experiments and releases.
        # 无论单路径或多路径，普通任务的导出只携带路径定义。
        assert task.to_dict()["validation"] == {"reference_paths": paths}
        if not legacy:
            explicit = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
                **validation, "event_order": "ordered", "allow_goal_only_success": False,
            }})
            assert explicit.to_dict() == task.to_dict()
        traces, reports, batch = [], [], []
        for seed, (log, budget) in enumerate(_logs()):
            trace = replay(task, log, max_steps=budget, seed=seed)
            row = trace.to_dict()
            if not legacy:
                assert row["event_order"] == "ordered" and row["allow_goal_only_success"] is False
                assert row == replay(explicit, log, max_steps=budget, seed=seed).to_dict(), (group, seed)
            if group == "ABCD" and "".join(e["type"] for e in log) == "ACBD":
                assert not row["success"] and row["metrics"]["event_completion_rate"] == 0.5
                assert row["path_progress"]["p0"]["credited_positions"] == [0, 2]
            traces.append(_digest(row))
            if seed % 11 == 0:
                batch.append(trace)
        for profile in ({}, {"success": True}, {"milestones": True}):
            for offset in range(4):
                report = build_report_payload(batch[offset::4], ReportContext("letters", scoring_profile=profile))
                if profile:
                    metric = "success_rate" if "success" in profile else "event_completion_rate"
                    assert set(report["aggregate"]) == {"episodes", metric}
                del report["package_version"]
                reports.append(_digest(report))
        results[f"replay {group}"] = traces
        results[f"report {group}"] = reports
    return results


def _settle(validation, labels, plan):
    from pivotbench.envs.enterprise.episode import finish_step

    events, paid, state, outputs = [], set(), {}, []
    for number, (size, primary) in enumerate(plan, 1):
        batch = [_event(c) for c in labels[:size]]
        labels = labels[size:]
        step = finish_step(
            batch[primary], scoring_events=batch[:primary], followups=batch[primary + 1:],
            raw_text="", current_step=number, max_steps=len(plan), scenario_id="letters",
            validation=validation, events=events, required_progress_state=state, paid_milestones=paid,
            config={}, discovered_hosts=set(),
            rewards_config={"step": -1, "success": 10, "milestones": {"A": 1, "B": 2, "C": 3, "D": 4}},
        )
        outputs.append([step.terminated, step.truncated, step.reward.value, step.info["event_completion_rate"]])
    return outputs, events


def _pathless(legacy):
    from pivotbench.benchmark import TaskSpec, replay
    from pivotbench.envs.enterprise.episode import finish_step

    def rewards(rows, validation):
        events, paid, state = [], set(), {}
        return [finish_step(
            row, raw_text="", current_step=i, max_steps=4, scenario_id="letters",
            validation=validation, events=events, required_progress_state=state, paid_milestones=paid,
            config={}, discovered_hosts=set(), rewards_config={"step": 0, "milestones": {"A": 2, "A:B": 7}},
        ).reward.value for i, row in enumerate(rows, 1)]

    spec = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": [{"type": "A"}, {"type": "A"}],
    }})
    aa = [_event("A"), _event("A")]
    imported = replay(spec, aa, max_steps=4).to_dict()["events"]
    ordinary = [_settle({}, letters, [(1, 0)] * 3)[0] for letters in product("ABCD", repeat=3)]
    if not legacy:
        defaults = {"event_order": "ordered", "allow_goal_only_success": False}
        assert ordinary == [_settle(defaults, letters, [(1, 0)] * 3)[0] for letters in product("ABCD", repeat=3)]
    return {
        "ordinary": ordinary,
        "raw": rewards(aa, {}),
        "imported": rewards(imported, {}),
        "unrelated": rewards(aa, {"memo": "letters"}),
        "targets": rewards([dict(_event("A"), target=t) for t in (None, "None", 1, 1.0)], {}),
        "separator": rewards([dict(_event("A"), target="B:C"), dict(_event("A:B"), target="C")], {}),
    }


def _steps(legacy):
    from pivotbench.benchmark import ReferenceSet

    # Each pair gives the batch size and the primary record's zero-based position.
    # 普通对照只含前置和主记录，后置记录改变了旧版结算规则，单独核对。
    single_batch = [(3, 2)]
    plans = [[(1, 0)] * 3, [(2, 1), (1, 0)], single_batch]
    results, followups, prefixes = {}, [], []
    for names in (("ABC",), ("AAB",), ("ABC", "BD"), ("AB", "CA")):
        paths = [[{"type": c, "event_id": f"{c}{i}"} for i, c in enumerate(name)] for name in names]
        validation = {"required_events": paths[0]} if len(paths) == 1 else {"reference_paths": paths}
        references = ReferenceSet.from_validation(validation)
        ordinary = []
        for labels in product("ABCD", repeat=3):
            for plan in plans:
                outputs, events = _settle(validation, labels, plan)
                match = references.replay(events, max_steps=len(plan))
                assert (outputs[-1][0], outputs[-1][3]) == (match.success, match.completion), (names, labels, plan)
                ordinary.append(_digest([outputs, events]))
                if plan == single_batch:
                    primary_last = outputs, events
            # One decision, identical evidence order, but a different primary record.
            for primary in (0, 1):
                outputs, events = _settle(validation, labels, [(3, primary)])
                prefix, _ = _settle(validation, labels[:primary + 1], [(primary + 1, primary)])
                prefixes.append(prefix[0])
                if legacy:
                    assert outputs == prefix, (names, labels, primary)
                if not legacy:
                    assert (outputs, events) == primary_last, (names, labels, primary)
                if names == ("ABC",) and labels == tuple("ABC") and primary == 0:
                    expected = [False, True, 0, 1 / 3] if legacy else [True, False, 15, 1]
                    assert outputs == [expected], outputs
                followups.append(outputs[0])
        results["steps " + "/".join(names)] = ordinary
    return results, followups, prefixes


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("The compatibility checks require assertions")
    root = Path.cwd().resolve()
    sys.path.insert(0, str(root))
    import pivotbench

    assert Path(pivotbench.__file__).resolve() == root / "pivotbench" / "__init__.py"
    assert pivotbench.__version__ == sys.argv[1]
    legacy = pivotbench.__version__ == "1.0.0"
    cases = _replays(legacy)
    steps, followups, prefixes = _steps(legacy)
    print(json.dumps({"common": {**cases, **steps}, "followups": followups, "prefixes": prefixes,
                      "pathless": _pathless(legacy)}))
