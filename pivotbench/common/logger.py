"""Structured logging utilities: support console and file output.

结构化日志工具：支持控制台与文件输出。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any


def get_logger(
    name: str = "pivotbench",
    level: int = logging.INFO,
    log_file: str | Path | None = None,
) -> logging.Logger:
    """Create or get a logger and optionally add file output.

    创建或获取日志器，并按需添加文件输出。
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    if not any(isinstance(handler, logging.StreamHandler) for handler in logger.handlers):
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

    if log_file is not None:
        file_path = Path(log_file)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        if not any(isinstance(handler, logging.FileHandler) and handler.baseFilename == str(file_path) for handler in logger.handlers):
            file_handler = logging.FileHandler(file_path, encoding="utf-8")
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)

    for handler in logger.handlers:
        handler.setLevel(level)
    return logger


def log_dict(logger: logging.Logger, record: dict[str, Any], level: int = logging.INFO) -> None:
    """Log a dictionary as JSON.

    以 JSON 形式记录字典。
    """
    logger.log(level, json.dumps(record, ensure_ascii=False, sort_keys=True))
