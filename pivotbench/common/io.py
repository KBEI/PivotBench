"""Generic file I/O utilities: support text, JSON, YAML, CSV, and Pickle.

通用文件读写工具：支持文本、JSON、YAML、CSV 与 Pickle。
"""

from __future__ import annotations

import csv
import json
import pickle
from pathlib import Path
from typing import Any

from pivotbench.core.portable import check_portable, parse_json

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


def read_text(path: str | Path) -> str:
    """Read a UTF-8 text file.

    读取 UTF-8 文本文件。
    """
    return Path(path).read_text(encoding="utf-8")


def write_text(path: str | Path, content: str) -> None:
    """Write a UTF-8 text file.

    写入 UTF-8 文本文件。
    """
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")


def read_json(path: str | Path) -> Any:
    """Read a JSON file.

    读取 JSON 文件。
    """
    return parse_json(read_text(path))


def write_json(path: str | Path, data: Any, indent: int = 2) -> None:
    """Write a JSON file.

    写入 JSON 文件。
    """
    check_portable(data, "JSON output")
    write_text(path, json.dumps(data, ensure_ascii=False, indent=indent, allow_nan=False))


def parse_yaml(text: str) -> Any:
    """Check each source mapping before SafeLoader flattens YAML merges.

    在 SafeLoader 展开 YAML 合并源之前，逐个检查原始映射。
    """
    import yaml

    class UniqueKeysLoader(yaml.SafeLoader):
        def compose_mapping_node(self, anchor):
            node = super().compose_mapping_node(anchor)
            seen = set()
            for key, _ in node.value:
                if not isinstance(key, yaml.ScalarNode):
                    raise ValueError(f"Invalid YAML key at {key.start_mark}")
                # The merge operator and a quoted literal "<<" are different keys.
                # 合并运算符与引号中的字面键名 << 含义不同。
                merge = key.tag == "tag:yaml.org,2002:merge"
                if merge or key.tag == "tag:yaml.org,2002:value":
                    name = key.value
                else:
                    name = self.construct_object(key)
                if (merge, name) in seen:
                    raise ValueError(f"Duplicate key {name!r} at {key.start_mark}")
                seen.add((merge, name))
            return node

    return yaml.load(text, Loader=UniqueKeysLoader)


def read_yaml(path: str | Path) -> Any:
    """Read a YAML file.

    读取 YAML 文件。
    """
    if yaml is None:
        raise RuntimeError("PyYAML is required to read YAML files")
    data = parse_yaml(read_text(path))
    return {} if data is None else data


def write_yaml(path: str | Path, data: Any) -> None:
    """Write a YAML file.

    写入 YAML 文件。
    """
    if yaml is None:
        raise RuntimeError("PyYAML is required to write YAML files")
    write_text(path, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))


def read_csv(path: str | Path) -> list[dict[str, str]]:
    """Read a CSV file as a list of dictionaries.

    读取 CSV 文件为字典列表。
    """
    with Path(path).open("r", encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path: str | Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    """Write a list of dictionaries to a CSV file.

    写入字典列表到 CSV 文件。
    """
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    names = fieldnames or (list(rows[0].keys()) if rows else [])
    with file_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=names)
        writer.writeheader()
        writer.writerows(rows)


def read_pickle(path: str | Path) -> Any:
    """Read a Pickle file.

    读取 Pickle 文件。
    """
    with Path(path).open("rb") as file:
        return pickle.load(file)


def write_pickle(path: str | Path, data: Any) -> None:
    """Write a Pickle file.

    写入 Pickle 文件。
    """
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("wb") as file:
        pickle.dump(data, file)
