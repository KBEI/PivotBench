"""Common output files for interactive and offline evaluation.

交互评测和离线回放共用的报告文件读写接口。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from pivotbench.core.outputs import staged_outputs
from pivotbench.core.portable import parse_json
from pivotbench.core.trace import EpisodeTrace
from pivotbench.report.core import write_json_report, write_jsonl_report, write_markdown_report
from pivotbench.suite.core import BenchmarkSuite, catalog_inputs


def _json_path(value: str | Path) -> Path:
    # Explorer and shell completion can add a matching pair around a pasted path.
    # 从文件资源管理器或终端粘贴路径时，路径两端可能带有一对引号。
    text = str(value).strip()
    if len(text) >= 2 and text[0] in ("'", '"') and text[-1] == text[0]:
        text = text[1:-1]
    path = Path(text).expanduser()
    if path.suffix.lower() == ".md":
        path = path.resolve().with_suffix(".json")
    elif path.suffix.lower() != ".json":
        raise ValueError("Enter the path to a .md or .json report")
    return path.resolve(strict=True)


def _read_report(path: Path) -> dict:
    report = parse_json(path.read_text(encoding="utf-8"))
    if not isinstance(report, dict) or not isinstance(report.get("episodes"), list):
        raise ValueError(f"Expected a benchmark report with episodes: {path}")
    return report


def load_report(path: str | Path) -> dict:
    """Load the JSON report for a Markdown or JSON path pasted from a terminal.

    根据从终端粘贴的 Markdown 或 JSON 文件路径加载对应的 JSON 报告。
    """
    return _read_report(_json_path(path))


def load_agent_reports(paths: Mapping[str, str | Path]) -> dict[str, dict]:
    """Load reports by caller label and reject paths that refer to the same file.

    按调用方提供的标签读取报告，拒绝不同路径指向同一文件的情况。
    """
    resolved: dict[str, Path] = {}
    for label, value in paths.items():
        path = _json_path(value)
        for other, previous in resolved.items():
            if path.samefile(previous):
                raise ValueError(f"{label}: same report file as {other}: {path}")
        resolved[label] = path
    return {label: _read_report(path) for label, path in resolved.items()}


def write_suite_reports(
    directory: Path,
    traces: list[EpisodeTrace],
    suite: BenchmarkSuite,
    *,
    input_files: Iterable[Path],
    baseline_id: str | None = None,
) -> None:
    """Validate all output paths and render the complete set before publishing any file.

    先校验所有输出路径并生成整套报告，再写入目标文件。
    """
    writers = {
        "benchmark_report.json": write_json_report,
        "episodes.jsonl": write_jsonl_report,
        "benchmark_report.md": write_markdown_report,
    }
    inputs = {path.resolve() for path in input_files} | catalog_inputs(suite)
    inputs.update(item.path.resolve() for item in suite.scenarios)
    with staged_outputs(directory, writers, inputs=inputs, kind="output") as staging:
        for name, write in writers.items():
            write(staging / name, traces, suite=suite, baseline_id=baseline_id)
