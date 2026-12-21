"""Read portable JSON records with line-numbered errors.

读取可移植的 JSON 记录，出错时报告行号。
"""

from typing import TextIO

from pivotbench.core.portable import parse_json


def json_lines(lines: TextIO):
    """Skip blank lines and yield each original line number with its decoded JSON value.

    跳过空行，依次返回原始行号和解析后的 JSON 值。
    """
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            yield line_number, parse_json(line)
        except ValueError as exc:
            raise ValueError(f"Invalid JSON at line {line_number}: {exc}") from exc
