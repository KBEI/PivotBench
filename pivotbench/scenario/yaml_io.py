"""Read a scenario document, preserving null for schema validation.

读取场景文档，保留 null 值供后续结构校验。
"""

from pathlib import Path
from typing import Any

from pivotbench.common.io import parse_yaml


def read_yaml(path: Path) -> Any:
    """Read and parse a UTF-8 YAML file, returning None for an empty document.

    按 UTF-8 读取并解析 YAML，空文档返回 None。
    """
    return parse_yaml(path.read_text(encoding="utf-8"))
