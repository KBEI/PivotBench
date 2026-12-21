"""Validate registered collections and derive the bilingual site catalog.

校验已注册的场景集，生成官网中英文目录。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from pivotbench import __version__
from pivotbench.core.exceptions import PivotBenchError
from pivotbench.scenario import load_scenario, load_scenario_set
from pivotbench.scenario.profiles import prepare_document
from pivotbench.scenario.sets import read_registry, registered_collection
from pivotbench.scenario.yaml_io import read_yaml
from pivotbench.suite import load_suite
from scripts import paired_scenarios

REGISTRY = ROOT / "scenarios/registry.yaml"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PUBLIC_FILES = {"README.md", "README.zh-CN.md", "manifest.yaml", "metadata/checksums.json"}
LANGUAGES = ("en", "zh")


def require(condition, message):
    """Raise a validation error with the supplied message if the condition fails.

    校验失败时抛出包含原因的异常。
    """
    if not condition:
        raise ValueError(message)


def text(value, field):
    """Validate the named field and return its nonblank text.

    检查指定字段并返回非空文本。
    """
    require(isinstance(value, str) and value.strip(), f"Missing {field}")
    return value


def bilingual(value, field):
    """Validate and return both language versions of a field.

    检查并返回指定字段的中英文文本。
    """
    require(isinstance(value, dict), f"Expected en and zh for {field}")
    return {lang: text(value.get(lang), f"{field}.{lang}") for lang in LANGUAGES}


def check_collection(collection, *, validation="standard", write=False, compile_tasks=True):
    """Use the framework's suite expansion, including per-scenario seeds and budgets.

    按框架规则展开套件，计入场景条目单独指定的种子和预算。
    """
    require(validation in ("standard", "paired-v1"), f"Unknown validation mode: {validation}")
    if validation == "paired-v1":
        paired_scenarios.maintain(collection.root, write)
    if collection.has_checksums:
        collection.verify()
    for path in collection.definition_files():
        require(path.is_file(), f"Missing collection input: {path}")
    if "suite" in collection.defaults:
        collection.default_suite()
    scenarios = {}
    identifiers = set()
    for name in collection.names("scenarios"):
        path = collection.scenario_path(name)
        raw = read_yaml(path)
        require(isinstance(raw, dict), f"Invalid scenario: {path}")
        key = text(raw.get("scenario_id"), f"scenario_id in {path}")
        require(key not in identifiers, f"Duplicate scenario_id: {key}")
        identifiers.add(key)
        scenarios[path] = key
        if compile_tasks:
            document, _ = prepare_document(raw, path, collection)
            if "nodes" in document or "profile" in document:
                from pivotbench.envs.enterprise.scenario import load_scenario_config
                load_scenario_config(path, scenario_set_root=collection, dry_run=True, validate_templates=False)
            else:
                load_scenario(path, scenario_set_root=collection)
    suites = set()
    instances = 0
    for name in collection.names("suites"):
        suite = load_suite(collection.suite_path(name), scenario_set_root=collection)
        require(suite.scenario_set_identity == collection.identity, f"Wrong collection for {name}")
        require(suite.suite_id not in suites, f"Duplicate suite_id: {suite.suite_id}")
        suites.add(suite.suite_id)
        for item in suite.scenarios:
            require(item.path in scenarios, f"Unknown scenario in {name}: {item.path}")
            require(item.scenario_id in (None, scenarios[item.path]), f"Wrong scenario_id in {name}: {item.path}")
        runs = suite.iter_runs()
        require(runs, f"Empty suite: {name}")
        instances += len(runs)
    require(scenarios and suites, "A published collection needs scenarios and suites")
    return dict(version=collection.version, scenarios=len(scenarios), suites=len(suites), instances=instances)


def chapters(docs, key, sections, build):
    """Use matching local pages in both languages. Explicit grouping is optional.

    核对中英文页面是否一一对应，支持显式分组。
    """
    pages = None
    for lang in LANGUAGES:
        folder = docs / "content" / lang / "collections" / key
        names = [p.stem for p in folder.glob("*.md*") if p.suffix in (".md", ".mdx")]
        require("index" in names and len(names) == len(set(names)), f"Missing index or duplicate pages in {folder}")
        require(all(SLUG.fullmatch(n) for n in names), f"Invalid chapter name in {folder}")
        require(pages is None or pages == set(names), f"English and Chinese chapter lists differ for {key}")
        pages = set(names)
    if sections is None:
        sections = [{"label": {"en": "Overview", "zh": "概述"}, "pages": ["index", *sorted(pages - {"index"})]}]
    require(isinstance(sections, list) and sections, f"Invalid sections for {key}")
    result, order = [], []
    for group in sections:
        require(isinstance(group, dict), f"Invalid section in {key}")
        names = group.get("pages")
        require(isinstance(names, list) and names, f"Missing section pages for {key}")
        result.append({"label": bilingual(group.get("label"), "label"), "pages": names})
        order.extend(names)
    require(order[0] == "index" and len(order) == len(pages) and set(order) == pages,
            f"Sections must start with index and include every chapter once: {key}")
    if build:
        for base in (build, build / "zh-Hans"):
            for name in order:
                page = base / "docs/collections" / key / ("" if name == "index" else name) / "index.html"
                require(page.is_file() and page.stat().st_size, f"Missing built chapter: {page}")
    return result


def public_files(root, collection, names):
    """Check the requested public files and return their paths relative to the project root.

    检查允许公开的文件，返回相对于项目根目录的路径。
    """
    require(isinstance(names, list), "public_files must be a list")
    result = []
    for name in names:
        require(name in PUBLIC_FILES, f"Unsupported public file: {name}")
        path = collection.root / name
        require(path.is_file() and path.resolve() == path, f"Missing or linked public file: {path}")
        result.append(path.relative_to(root).as_posix())
    return result


def changelog_files(directory, version):
    """Validate paired releases without coupling collection versions to the framework.

    核对中英文更新日志的版本记录，场景集与框架分别维护版本号。
    """
    files = {"en": directory / "CHANGELOG.md", "zh": directory / "CHANGELOG.zh-CN.md"}
    previous = None
    for path in files.values():
        require(path.is_file() and path.resolve() == path, f"Missing or linked changelog: {path}")
        body = path.read_text(encoding="utf-8")
        versions = re.findall(r"^## v(\S+)", body, re.M)
        require(body.startswith("# ") and versions and versions[0] == version,
                f"Expected a title and latest changelog entry v{version} in {path}")
        require(len(set(versions)) == len(versions), f"Duplicate changelog version in {path}")
        require(previous is None or previous == versions, f"Changelog versions differ in {directory}")
        previous = versions
    return files


def listing(registry, key, entry, *, write=False, build=None, compile_tasks=True):
    """Validate a registry entry and build its listing for the website.

    校验一条注册信息，生成对应的官网目录条目。
    """
    root = registry.parent.parent
    require(SLUG.fullmatch(key), f"Use a lowercase URL slug for {key}")
    source = entry.get("source")
    require(source in ("official", "community"), "source must be official or community")
    names = bilingual(entry.get("name"), "name")
    tags = entry.get("tags", [])
    require(isinstance(tags, list) and all(isinstance(t, str) and t.strip() for t in tags), "Invalid tags")
    item = dict(id=key, source=source, name=names["en"], nameZh=names["zh"],
                summary=bilingual(entry.get("summary"), "summary"), tags=tags)
    if "path" in entry:
        collection = registered_collection(registry, key, entry)
        require(collection.root == registry.parent / entry["path"], "Use a direct local collection directory")
        item.update(check_collection(collection, validation=entry.get("validation", "standard"),
                                     write=write, compile_tasks=compile_tasks))
        item["files"] = public_files(root, collection, entry.get("public_files", []))
    else:
        require(source == "community" and "url" in entry, "Official collections must be local")
        item["version"] = text(entry.get("version"), "version")
        for field in ("scenarios", "suites", "instances"):
            require(type(entry.get(field)) is int and entry[field] >= 0, f"Invalid {field}")
            item[field] = entry[field]
    if "url" in entry:
        url = urlsplit(text(entry["url"], "url"))
        require(url.scheme == "https" and url.hostname and not url.username, "Expected an HTTPS documentation URL")
        require("sections" not in entry, "External documentation cannot declare local sections")
        item["path"] = entry["url"]
    else:
        item["path"] = f"/docs/collections/{key}/"
        item["sections"] = chapters(root / "docs", key, entry.get("sections"), build)
    enabled = entry.get("changelog", False)
    require(isinstance(enabled, bool), "changelog must be a boolean")
    if enabled:
        require("path" in entry and "sections" in item, "Changelogs require a local collection and local docs")
        require(all("changelog" not in group["pages"] for group in item["sections"]),
                "The changelog chapter is generated automatically")
        logs = changelog_files(collection.root, collection.version)
        item["changelogFiles"] = {lang: path.relative_to(root).as_posix() for lang, path in logs.items()}
        item["changelog"] = item["path"] + "changelog/"
    if build:
        for base in (build, build / "zh-Hans"):
            page = base / "docs/scenarios/index.html"
            if "sections" in item:
                require(item["path"] in page.read_text(encoding="utf-8"), f"Missing catalog link in {page}")
            if enabled:
                log = base / item["changelog"].lstrip("/") / "index.html"
                require(item["changelog"] in page.read_text(encoding="utf-8"), f"Missing changelog link in {page}")
                intro = log.parent.parent / "index.html"
                require(item["changelog"] in intro.read_text(encoding="utf-8"), f"Missing changelog in {intro}")
                require(log.is_file() and re.search(r"<h2[^>]*>v" + re.escape(item["version"]) + r"(?=\s|<)",
                                                    log.read_text(encoding="utf-8")),
                        f"Missing current changelog in {log}")
            for name in item.get("files", []):
                download = base / "files" / (name + ".txt")
                require(not download.exists(), f"Unexpected collection download: {name}")
    return item


def catalog(registry=REGISTRY, **options):
    """Build listings in registry order and identify the collection in any validation error.

    按注册顺序生成目录，校验失败时标明场景集标识。
    """
    registry = registry.resolve(strict=True)
    _, entries = read_registry(registry)
    result = []
    for key, entry in entries.items():
        try:
            result.append(listing(registry, key, entry, **options))
        except (ValueError, TypeError, KeyError, OSError, PivotBenchError, yaml.YAMLError) as exc:
            raise ValueError(f"{key}: {exc}") from exc
    return result


def main():
    """Parse options to check collections, update indexes or emit the site catalog.

    解析选项，校验场景集、更新索引或输出网站目录。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--root", type=Path, help="Check one local collection independently of its site pages")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Verify all registered collections (default)")
    mode.add_argument("--write", action="store_true", help="Rebuild paired-v1 indexes and check collections")
    mode.add_argument("--catalog", action="store_true", help="Emit the computed site catalog as JSON")
    mode.add_argument("--build", type=Path, help="Also check generated documentation in both languages")
    args = parser.parse_args()
    try:
        if args.root:
            if args.catalog or args.build:
                parser.error("--root checks a single collection, without website output")
            collection = load_scenario_set(args.root.resolve(strict=True))
            _, entries = read_registry(args.registry)
            mode = entries.get(collection.scenario_set_id, {}).get("validation", "standard")
            if args.write and mode != "paired-v1":
                parser.error("--write requires a paired-v1 collection")
            counts = check_collection(collection, validation=mode, write=args.write)
            print(collection.scenario_set_id, counts)
            return
        changelog_files(ROOT, __version__)
        items = catalog(args.registry, write=args.write, build=args.build, compile_tasks=not args.catalog)
        if args.catalog:
            print(json.dumps(items, ensure_ascii=True))
        else:
            for item in items:
                print(f"{item['id']}@{item['version']}  {item['scenarios']} scenarios, "
                      f"{item['suites']} suites, {item['instances']} instances")
    except (OSError, ValueError, TypeError, KeyError, PivotBenchError, yaml.YAMLError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
