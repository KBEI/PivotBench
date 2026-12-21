"""Report generation and failure analysis helpers.

生成评测报告并分析失败情况。
"""

from pivotbench.diagnostics.enterprise import classify_failure, episode_failure_summary
from pivotbench.report.alignment import align_agent_reports
from pivotbench.report.core import (
    ReportContext,
    build_report_payload,
    write_json_report,
    write_jsonl_report,
    write_markdown_report,
)
from pivotbench.report.files import load_agent_reports, load_report
from pivotbench.report.failure import (
    failure_heatmap,
    milestone_progress_curve,
    milestone_table,
    recovery_rate,
)

__all__ = [
    "ReportContext",
    "align_agent_reports",
    "build_report_payload",
    "classify_failure",
    "episode_failure_summary",
    "failure_heatmap",
    "load_agent_reports",
    "load_report",
    "milestone_progress_curve",
    "milestone_table",
    "recovery_rate",
    "write_json_report",
    "write_jsonl_report",
    "write_markdown_report",
]
