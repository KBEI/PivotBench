"""Utilities for comparing success rates across evaluations.

绘制不同评测结果的成功率对比图。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _prepare_output(path: str | Path) -> Path:
    """Prepare the output path and create parent directories.

    准备输出路径并创建父目录。
    """
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    return output


def plot_success_rate(labels: list[str], rates: list[float], output_path: str | Path, title: str = "Success Rate") -> Path:
    """Plot a success-rate bar chart and save it as an image.

    绘制成功率柱状图并保存为图片。
    """
    if len(labels) != len(rates):
        raise ValueError("labels and rates must have the same length")
    output = _prepare_output(output_path)
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    ax.bar(labels, rates)
    ax.set_title(title)
    ax.set_xlabel("Agent")
    ax.set_ylabel("Success Rate")
    ax.set_ylim(0.0, 1.0)
    fig.tight_layout()
    fig.savefig(output)
    plt.close(fig)
    return output


def save_summary(path: str | Path, summary: dict[str, Any]) -> None:
    """Save a summary text file.

    保存摘要文本。
    """
    _prepare_output(path).write_text(repr(summary), encoding="utf-8")
