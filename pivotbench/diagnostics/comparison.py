"""Pair identities and common-event diagnostics for comparable episodes.

确定回合配对关系并分析配对回合的共同事件。
"""

from collections.abc import Iterable, Mapping
import re
from statistics import fmean
from typing import Any, NamedTuple

from pivotbench.core.portable import check_scenario_set
from pivotbench.core.task import preserve_legacy_labels

from .progress import _common_event_measures, recorded_field, resolve_scoring_policy


_Row = Mapping[str, Any]
_Source = _Row | Iterable[_Row]


class _Key(NamedTuple):
    model_seed: int | None
    pair_id: str
    seed: int
    scenario_id: str = ""
    instance_id: str = ""

    def check_sources(self, canonical: _Row | None, variant: _Row | None) -> None:
        """An implicit task ID is local to its collection and version.

        用于隐式配对的任务标识只在同一场景集和版本内有效。
        """
        if not self.pair_id and canonical != variant:
            raise ValueError("Different scenario sets or versions require an explicit pair_id on both sides")

    def record(self) -> dict[str, Any]:
        """Keep explicit pair IDs distinct from default task identities in reports.

        在报告中区分显式配对标识与默认任务标识。
        """
        data: dict[str, Any] = {"model_seed": self.model_seed, "seed": self.seed}
        if self.pair_id:
            data["pair_id"] = self.pair_id
        else:
            if self.scenario_id:
                data["scenario_id"] = self.scenario_id
            if self.instance_id:
                data["instance_id"] = self.instance_id
        return data


def comparison_source(row: _Row, report: _Row | None = None) -> _Row | None:
    """Resolve the source even when an explicit pair ID permits two different origins.

    即使显式配对允许跨来源比较，也要核对每个回合自身的来源信息。
    """
    origin = recorded_field("scenario_set", row, row.get("metadata", {}), report or {})
    if origin is not None:
        check_scenario_set(origin)
    return origin


def resolve_model_seed(row: _Row, report: _Row | None = None) -> int | None:
    """Read one optional training seed consistently across report and episode fields.

    从报告和回合字段读取可选的训练种子，检查各处声明是否一致。
    """
    seed = recorded_field("model_seed", row, row.get("metadata", {}), report or {})
    if seed is not None and type(seed) is not int:
        raise ValueError("Expected integer model_seed")
    return seed


def _pair_key(row: _Row, metadata: _Row, model: int | None, seed: int) -> _Key:
    """Use an explicit pair ID when supplied. Otherwise keep the full scenario and instance
    identifiers.

    优先采用显式配对标识，否则保留场景和实例的完整标识。
    """
    explicit = []
    for name in ("pair_id", "canonical_pair_id"):
        if name in row or name in metadata:
            value = recorded_field(name, row, metadata)
            if type(value) not in (str, int) or not str(value) or str(value).strip() != str(value):
                raise ValueError(f"Invalid {name}")
            explicit.append(str(value))
    # Keep both complete identifiers. An instance label may be local to its scenario, and a number
    # in a name is never evidence of a relationship.
    # 保留两个完整标识。实例标识可能仅在所属场景内有效，名称中的数字不足以证明配对关系。
    identity = {}
    for name in ("scenario_id", "instance_id"):
        value = recorded_field(name, row, metadata)
        if value is None:
            continue
        if not isinstance(value, str) or not value or value.strip() != value:
            raise ValueError(f"Invalid {name}")
        # Check embedded seeds without stripping any part of the identifier.
        # 核对标识中包含的种子，保留完整标识。
        suffix = re.fullmatch(r"(.*):seed_(-?[0-9]+)", value)
        if suffix and (not suffix[1] or int(suffix[2]) != seed):
            raise ValueError(f"Conflicting seed in {name}")
        identity[name] = value
    if explicit:
        if len(set(explicit)) != 1:
            raise ValueError("Conflicting pair_id and canonical_pair_id")
        return _Key(model, explicit[0], seed)
    if not identity:
        raise ValueError("Missing pair_id, scenario_id or instance_id")
    return _Key(model, "", seed, **identity)


def comparison_key(row: _Row, report: _Row | None = None) -> tuple[tuple, _Key]:
    """Use one identity rule for cross-suite comparisons and within-report gaps.

    跨套件比较和报告内退化统计共用同一套配对规则。
    """
    if not isinstance(row, Mapping) or not isinstance(row.get("metadata", {}), Mapping):
        raise ValueError("Invalid episode or metadata")
    metadata = row.get("metadata", {})
    sources = (row, metadata, report or {})
    group = tuple(recorded_field(k, *sources) for k in ("method", "baseline_id", "difficulty"))
    if any(v is not None and (not isinstance(v, str) or not v.strip()) for v in group):
        raise ValueError("Invalid method, baseline_id or difficulty")
    seed = recorded_field("seed", row, metadata)
    if type(seed) is not int:
        raise ValueError("Expected integer seed")
    return group, _pair_key(row, metadata, resolve_model_seed(row, report), seed)


def _index(source: _Source, side: str) -> tuple[dict[_Key, dict[str, Any]], tuple]:
    """Index one side of a comparison and reject duplicate keys or mixed groups.

    按回合配对键索引一侧的记录，拒绝重复键和混合分组。
    """
    report = source if isinstance(source, Mapping) else {}
    rows = report.get("episodes") if isinstance(source, Mapping) else source
    if not isinstance(rows, Iterable) or isinstance(rows, (str, bytes, Mapping)):
        raise ValueError(f"{side} must contain an iterable of episode records")

    indexed = {}
    group = None
    for row in rows:
        current, key = comparison_key(row, report)
        if group is not None and current != group:
            raise ValueError(f"Mixed methods or difficulties in {side}")
        group = current
        if key in indexed:
            raise ValueError(f"Duplicate {side} episode pair key {key}")
        metadata = row.get("metadata", {})
        order, allow_goal = resolve_scoring_policy(row, report)
        if report.get("report_schema_version") == "1.0.0" and report.get("package_version") == "1.0.0":
            metadata = preserve_legacy_labels(metadata)
        comparison = recorded_field("comparison_path_id", row, metadata)
        selected = recorded_field("selected_path_id", row, metadata)
        # The paired reader needs the original metrics and evidence to verify each path.
        # 保留原始指标和日志，使配对读取方能够核对各路径的计分依据。
        indexed[key] = {
            **row, "metadata": metadata,
            "comparison_path_id": comparison,
            "selected_path_id": selected,
            "path_progress": recorded_field("path_progress", row, metadata),
            "scenario_set": comparison_source(row, report),
            "event_order": order,
            "allow_goal_only_success": allow_goal,
        }
        # Preserve absence so the comparison path can supply its own IDs.
        # 区分字段缺失与显式空值，比较路径可能已单独声明事件标识。
        if comparison == selected and ("required_event_ids" in row or "required_event_ids" in metadata):
            indexed[key]["required_event_ids"] = recorded_field("required_event_ids", row, metadata)
    if group is None:
        raise ValueError(f"Empty {side} suite")
    return indexed, group


def compare_suites(canonical: _Source, variant: _Source, *, strict: bool = True) -> dict[str, Any]:
    """Compare two decoded reports or iterables of episode dictionaries.

    Supply one method and difficulty at a time. Pair by optional model_seed,
    explicit pair_id (alias canonical_pair_id) and evaluation seed. Without an
    explicit ID, scenario_id and instance_id must match exactly, including
    which fields are present. Unrelated names can only be paired by assigning
    the same explicit pair ID on both sides.

    Each pair has equal weight. The delta is variant minus canonical in units
    of completion fraction. Strict mode requires identical key sets. Pass
    strict=False to use their intersection and inspect both unmatched lists.
    Invalid keys, duplicates, no pairs or invalid paths in a pair always fail.
    Each side retains its own scoring policy. Partial unordered paths require credited_indices.

    比较两份已解析的报告或两组回合字典。每次比较限同一方法和难度，按评测种子、可选的 model_seed 和配对标识对齐。任务改名、
    场景集或版本不一致时，双方须指定相同的 pair_id 或其别名 canonical_pair_id。省略配对标识时，
    双方的 scenario_id 和 instance_id 必须在字段有无及取值上完全一致。各对等权，
    差值为变体的共同事件完成率减去基准值。默认要求两侧配对键集合相同。设为 strict=False 时仅比较交集，并分别列出未配对项。
    无效键、重复键、没有匹配对或配对路径无效均会报错。
    两侧各自保留原计分规则，部分完成的无序路径必须提供 credited_indices。
    """
    if type(strict) is not bool:
        raise ValueError("strict must be a boolean")
    left, left_group = _index(canonical, "canonical")
    right, right_group = _index(variant, "variant")
    if left_group != right_group:
        raise ValueError("Reports must agree on method, baseline_id and difficulty")
    if strict and left.keys() != right.keys():
        raise ValueError("Unmatched episode keys; use strict=False to inspect partial coverage")
    pairs = []
    for key in sorted(left.keys() & right.keys(), key=lambda k: (k.model_seed is not None, k)):
        key.check_sources(left[key]["scenario_set"], right[key]["scenario_set"])
        try:
            pairs.append({**key.record(), **_common_event_measures(left[key], right[key])})
        except ValueError as error:
            raise ValueError(f"Invalid comparison for {key}: {error}") from error
    if not pairs:
        raise ValueError("No matched episode keys")
    return {
        "n_pairs": len(pairs),
        "pairs": pairs,
        "unmatched_canonical": [k.record() for k in left if k not in right],
        "unmatched_variant": [k.record() for k in right if k not in left],
        **{metric: fmean(p[metric] for p in pairs) for metric in (
            "canonical_common_completion", "variant_common_completion", "delta_common_completion",
        )},
    }
