"""Open-Tool workspace path handling.

处理 OpenTool 工作区中的路径。
"""

from __future__ import annotations

from pathlib import Path


def resolve_workspace_path(path: str, *, dry_run: bool, root: str | Path | None) -> Path:
    """Resolve a workspace path and reject dry-run paths that escape the workspace root.

    解析工作区路径，拒绝模拟运行中超出工作区根目录的路径。
    """
    if not dry_run:
        return Path(path)
    if root is None:
        raise ValueError("dry-run workspace root is required")
    workspace_root = Path(root).resolve()
    candidate = (workspace_root / path).resolve()
    if workspace_root not in candidate.parents and candidate != workspace_root:
        raise ValueError("path escapes open-tool workspace")
    return candidate

