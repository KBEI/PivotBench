"""Check and regenerate indexes for paired-v1 collections.

检查并重新生成 paired-v1 场景集的索引。
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import tempfile

import yaml


INDEX = "metadata/scenario_metadata.json"
SPLITS = "metadata/split_manifest.json"
LOCK = "metadata/checksums.json"
LEVELS = ("easy", "medium", "hard")


def require(condition, message):
    """Raise a validation error with the supplied message if the condition fails.

    条件不满足时抛出指定的校验错误。
    """
    if not condition:
        raise ValueError(message)


def checked_path(root, name):
    """Only use known relative paths. Do not traverse links or directory junctions.

    只接受已知的相对路径，不跟随符号链接或目录联接点。
    """
    path = root / name
    for part in (path, *path.parents):
        if part == root:
            break
        require(not part.is_symlink() and part.resolve() == part, f"Unexpected link at {part}")
    require(path.is_relative_to(root), f"Path outside the scenario set: {name}")
    return path


def documents(root, folder):
    """Yield relative paths and raw YAML bytes in a stable traversal order.

    按固定顺序遍历 YAML 文件，返回相对路径和文件原始内容。
    """
    base = checked_path(root, folder)
    require(base.is_dir(), f"Missing directory: {base}")
    for item in sorted(base.iterdir()):
        name = item.relative_to(root).as_posix()
        path = checked_path(root, name)
        if path.is_dir():
            yield from documents(root, name)
        else:
            require(path.is_file() and path.suffix == ".yaml", f"Unexpected input: {name}")
            yield name, path.read_bytes()


def parse(name, raw):
    """Parse a YAML document and require a top-level mapping.

    读取 YAML 文档，要求顶层为映射。
    """
    data = yaml.safe_load(raw)
    require(isinstance(data, dict), f"Expected a mapping in {name}")
    return data


def encoded(data):
    """Encode indented JSON as UTF-8 with a trailing newline.

    将数据编码为带缩进和行尾换行的 UTF-8 JSON。
    """
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def generate(root):
    """Validate the collection and generate pairing indexes, split metadata and checksums.

    校验场景集定义，生成配对索引、划分清单和校验值。
    """
    inputs = {"manifest.yaml": checked_path(root, "manifest.yaml").read_bytes()}
    manifest = parse("manifest.yaml", inputs["manifest.yaml"])
    require(manifest.get("schema") == "pivotbench.scenario-set/v1"
            and isinstance(manifest.get("scenario_set_id"), str) and manifest["scenario_set_id"].strip()
            and isinstance(manifest.get("version"), str) and manifest["version"].strip(),
            "Expected a versioned PivotBench scenario set")
    expected = {
        "directories": {"scenarios": "sources", "suites": "suites"},
        "suite_paths": "scenario_set",
        "profiles": {level: f"profiles/{level}.yaml" for level in LEVELS},
        "metadata": {"scenario_metadata": INDEX, "split_manifest": SPLITS},
        "checksums": LOCK,
    }
    for key, value in expected.items():
        require(manifest.get(key) == value, f"Unexpected {key} in manifest.yaml")
    require("aliases" not in manifest and "alias_index" not in manifest, "Use canonical names only")
    profiles = dict(documents(root, "profiles"))
    require(set(profiles) == set(manifest["profiles"].values()), "Profile membership mismatch")
    for name, raw in profiles.items():
        defaults = parse(name, raw)["defaults"]
        require(defaults["difficulty"] == Path(name).stem, f"Wrong profile level in {name}")
        require(defaults["evaluation_protocol"] == {
            "name": "standard", "version": "1.0.0", "strict_rl_action_semantics": False,
        }, f"Unexpected evaluation protocol in {name}")
    inputs.update(profiles)
    sources = dict(documents(root, "sources"))
    inputs.update(sources)
    suites = dict(documents(root, "suites"))
    inputs.update(suites)
    default = manifest["defaults"]["suite"]
    require(f"suites/{default}.yaml" in suites, f"Missing default suite: {default}")

    rows, splits, seen, pairings = [], {}, set(), {}
    for name, raw in suites.items():
        suite = parse(name, raw)
        split = suite["suite_id"]
        logical_name = Path(name).relative_to("suites").with_suffix("")
        level, partition = logical_name.parts[:2]
        require(level in LEVELS and level == suite["difficulty"], f"Wrong difficulty in {name}")
        require(isinstance(split, str) and split and split not in splits, f"Invalid or duplicate suite ID in {name}")
        members = suite["scenarios"]
        require(isinstance(members, list) and members, f"Missing scenarios in {name}")
        splits[split] = []
        paired = partition in {"test", "perturb", "ood"}
        keys = set()
        for member in members:
            key, path = member["scenario_id"], member["path"]
            # Exact lookup against discovered inputs avoids resolving paths supplied by a suite.
            # 在已发现的输入文件中精确查找，避免直接解析套件给出的路径。
            require(isinstance(path, str) and path in sources, f"Unknown or repeated source in {name}: {path}")
            expected_path = Path("sources") / logical_name / f"{key}.yaml"
            require(path == expected_path.as_posix(), f"Unexpected source location: {path}")
            source = parse(path, sources.pop(path))
            meta = source["metadata"]
            require(key == source["scenario_id"] == meta["scenario_id"] and key not in seen,
                    f"Invalid or duplicate scenario ID in {path}")
            seen.add(key)
            require(source["profile"] == meta["difficulty"] == level and meta["split_name"] == split,
                    f"Profile or split mismatch in {path}")
            require(meta["schema_version"] == "pivotbench.scenario-metadata/v1"
                    and meta["benchmark"] == "pivotbench", f"Wrong metadata schema in {path}")
            if paired:
                pair = meta["pair_id"]
                require(isinstance(pair, str) and pair and pair not in keys, f"Invalid pair ID in {path}")
                require(partition != "test" or key == pair, f"Test pair ID must match its scenario in {path}")
                keys.add(pair)
            else:
                require("pair_id" not in meta, f"Unexpected pair ID in {path}")
            rows.append({**meta, "path": path})
            splits[split].append({"scenario_id": key, "path": path})
        if paired:
            pairings[name] = keys
    require(not sources, f"Unreferenced sources: {sorted(sources)}")
    for name, keys in pairings.items():
        canonical = f"suites/{name.split('/')[1]}/test.yaml"
        require(keys == pairings.get(canonical), f"Unmatched pair IDs in {name}")

    common = {"scenario_set_id": manifest["scenario_set_id"], "version": manifest["version"],
              "benchmark": "pivotbench", "scenario_count": len(rows)}
    indexes = {
        INDEX: encoded({"schema_version": "pivotbench.scenario-metadata/v1", **common, "scenarios": rows}),
        SPLITS: encoded({"schema_version": "pivotbench.split-manifest/v1", **common, "splits": splits}),
    }
    inputs.update(indexes)
    checksums = {key: sha256(data).hexdigest() for key, data in sorted(inputs.items())}
    return {**indexes, LOCK: encoded(checksums)}


def maintain(root, write=False):
    """Check generated files, update them on request and return the lock file digest.

    检查生成文件，按需更新并返回锁文件的摘要。
    """
    root = root.resolve(strict=True)
    outputs = generate(root)
    changed = []
    for name, expected in outputs.items():
        path = checked_path(root, name)
        if path.exists():
            require(path.is_file(), f"Expected an ordinary file: {name}")
            if path.read_bytes() == expected:
                continue
        changed.append(name)
    if changed and not write:
        raise ValueError("Missing or stale files: " + ", ".join(changed))
    # Validate all inputs and destinations before replacing any files. Write the lock last.
    # 替换文件前先校验全部输入和目标路径，最后写入锁文件。
    for name in changed:
        path = checked_path(root, name)
        path.parent.mkdir(exist_ok=True)
        stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(outputs[name])
            temp.chmod(0o644)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return sha256(outputs[LOCK]).hexdigest()
