"""Stage related files together so ordinary write failures preserve the previous run.

先将相关文件写入同一临时目录，写入失败时保留上一次运行的结果。
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory


@contextmanager
def staged_outputs(
    directory: Path, names: Iterable[str], *, inputs: set[Path], kind: str,
) -> Iterator[Path]:
    """Validate paths and prepare the complete set before replacing any target.

    校验输出路径，待全部文件准备就绪后再替换目标文件。
    """
    root = directory.resolve()
    files = tuple(names)
    for name in files:
        target = directory / name
        resolved = target.resolve()
        if (target.is_symlink() or not resolved.is_relative_to(root) or resolved in inputs
                or (target.exists() and not target.is_file())):
            raise ValueError(f"Choose {'an' if kind == 'output' else 'a'} {kind} directory separate from input files")
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".pivotbench-", dir=directory) as temporary:
        staging = Path(temporary) / "next"
        previous = Path(temporary) / "previous"
        for name in files:
            (staging / name).parent.mkdir(parents=True, exist_ok=True)
        yield staging

        # Prepare every parent and backup before the first replacement. A locked destination on
        # Windows may still fail partway through publication.
        # 首次替换前建好各级目录并备份现有文件。Windows 上的文件锁仍可能导致替换中途失败。
        for name in files:
            if not (staging / name).is_file():
                raise ValueError(f"Missing staged file: {name}")
            target = directory / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file():
                backup = previous / name
                backup.parent.mkdir(parents=True, exist_ok=True)
                copy2(target, backup)
        written = []
        try:
            for name in files:
                (staging / name).replace(directory / name)
                written.append(name)
        except OSError:
            for name in reversed(written):
                backup = previous / name
                if backup.is_file():
                    backup.replace(directory / name)
                else:
                    (directory / name).replace(staging / name)
            raise
