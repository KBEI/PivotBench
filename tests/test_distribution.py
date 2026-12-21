"""Check that the published Python package works without a source checkout.

检查只安装 Python 发行包时能否独立运行。
"""

import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import zipfile
from email.parser import BytesParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

import yaml

from pivotbench import __version__


ROOT = Path(__file__).resolve().parents[1]


def check_package_metadata(raw):
    metadata = BytesParser().parsebytes(raw)
    assert metadata["Author"] == "PivotBench Team"
    assert metadata["License-Expression"] == "Apache-2.0"
    assert metadata.get_all("License-File") == ["LICENSE"]
    description = metadata.get_payload(decode=True).decode("utf-8").replace("\r\n", "\n")
    assert description.strip() == (ROOT / "docs/package/README.md").read_text(encoding="utf-8").strip()
    assert not local_targets(description)


def local_targets(markdown):
    links = re.findall(r'\]\(([^)\s]+)\)|(?:href|src)="([^"]+)"', markdown)
    urls = (urlsplit(md or html) for md, html in links)
    return {unquote(url.path) for url in urls if url.path and not url.scheme and not url.netloc}


def test_citation_matches_release():
    citation = yaml.safe_load((ROOT / "CITATION.cff").read_text(encoding="utf-8"))
    assert citation["version"] == __version__
    assert citation["license"] == "Apache-2.0"
    assert citation["type"] == "software"
    assert citation["authors"] == [{"name": "PivotBench Team"}]
    assert citation["repository-code"] == "https://github.com/KBEI/PivotBench"
    assert "preferred-citation" not in citation

    # The homepage uses the downloadable file. GitHub and Python packages need inline copies.
    # 首页读取可下载的条目，GitHub 和 Python 发行包则需要内嵌相同内容。
    bibtex = (ROOT / "docs/static/pivotbench.bib").read_text(encoding="utf-8").strip()
    assert bibtex.startswith("@misc{pivotbench2026,")
    assert "author = {{" + citation["authors"][0]["name"] + "}}" in bibtex
    title = citation["title"].replace("PivotBench", "{PivotBench}", 1)
    assert "title = {" + title + "}" in bibtex
    assert "year = {2026}" in bibtex
    assert r"howpublished = {\url{" + citation["repository-code"] + "}}" in bibtex
    assert "note = {Version " + __version__ + "}" in bibtex
    for lang, name in (("en", "README.md"), ("zh", "README.zh-CN.md")):
        for page in (ROOT / name, ROOT / "docs/package" / name, ROOT / "docs/content" / lang / "citation.md"):
            text = page.read_text(encoding="utf-8")
            assert re.findall(r"^```bibtex\n(.*?)\n```$", text, re.M | re.S) == [bibtex], page


def test_standalone_distribution(tmp_path_factory):
    base = tmp_path_factory.mktemp("dist")
    src = base / "src"
    out = base / "out"
    out.mkdir()
    shutil.copytree(ROOT / "pivotbench", src / "pivotbench",
                    ignore=shutil.ignore_patterns("__pycache__"))
    public_files = ("LICENSE", "CITATION.cff", "CHANGELOG.md", "CHANGELOG.zh-CN.md")
    readmes = ("README.md", "README.zh-CN.md")
    shutil.copytree(ROOT / "docs/package", src / "docs/package")
    for name in (*public_files, "pyproject.toml", "MANIFEST.in", "build_sdist.py", "SECURITY.md", *readmes):
        shutil.copyfile(ROOT / name, src / name)
    # A local checkout might contain data or examples. Keep them out of both archives.
    # 两个 Python 发行包都应排除工作目录中的实验数据和示例。
    for name in ("scenarios", "scripts", "tests", "examples", "docs", "docker", "runs"):
        (src / name).mkdir(exist_ok=True)
        (src / name / "sentinel.py").write_text("", encoding="utf-8")
    subprocess.run(
        [sys.executable, "-B", "-c",
         "from setuptools.build_meta import build_sdist; build_sdist('../out')"],
        cwd=src, check=True,
    )
    package = f"pivotbench-{__version__}"
    sdist = out / f"{package}.tar.gz"
    # Only the sdist is available as build input. Keep this smoke test offline.
    # 离线构建时只提供 Python 源码包作为输入。
    pip = [sys.executable, "-B", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir"]
    subprocess.run(
        [*pip, "wheel", "--no-index", "--no-deps", "--no-build-isolation", "--wheel-dir", str(out), str(sdist)],
        cwd=base, check=True,
    )
    wheel = out / f"{package}-py3-none-any.whl"
    expected = {p.relative_to(src).as_posix() for p in (src / "pivotbench").rglob("*.py")}
    with zipfile.ZipFile(wheel) as archive:
        assert archive.testzip() is None
        check_package_metadata(archive.read(f"{package}.dist-info/METADATA"))
        assert archive.read(f"{package}.dist-info/licenses/LICENSE") == (ROOT / "LICENSE").read_bytes()
        files = archive.namelist()
        assert all(f.startswith(("pivotbench/", f"{package}.dist-info/")) for f in files)
        assert {f for f in files if f.startswith("pivotbench/")} == expected
    with tarfile.open(sdist) as archive:
        check_package_metadata(archive.extractfile(f"{package}/PKG-INFO").read())
        for name in public_files:
            assert archive.extractfile(f"{package}/{name}").read() == (ROOT / name).read_bytes()
        files = {PurePosixPath(f.name).relative_to(package).as_posix()
                 for f in archive if f.isfile()}
        assert {f for f in files if f.endswith(".py")} == expected | {"build_sdist.py"}
        assert {f for f in files if f.startswith("docs/package/")} == {f"docs/package/{r}" for r in readmes}
        assert all("/" not in f or f.startswith(("pivotbench/", "PivotBench.egg-info/",
                                                 "pivotbench.egg-info/", "docs/package/")) for f in files)
        for name in (*readmes, "SECURITY.md"):
            assert (src / name).read_bytes() == (ROOT / name).read_bytes()
            assert name in files
        for name in files:
            if not name.endswith(".md"):
                continue
            doc = archive.extractfile(f"{package}/{name}").read().decode("utf-8")
            targets = local_targets(doc)
            for target in targets:
                assert (PurePosixPath(name).parent / target).as_posix() in files, (name, target)
            if name in readmes:
                assert not targets
                assert doc == (ROOT / "docs/package" / name).read_text(encoding="utf-8")
                site = "https://kbei.github.io/PivotBench/"
                home = site + ("zh-Hans/" if name == "README.zh-CN.md" else "")
                for page in ("quickstart", "changelog", "safety", "license"):
                    assert f"]({home}docs/{page}/)" in doc
                assert "pivotbench-replay --help" in doc and "python -m pip install ." in doc
            if name == "SECURITY.md":
                assert "docs/content/en/safety.md" in doc and "docs/content/zh/safety.md" in doc

    demo = base / "demo"
    shutil.copytree(ROOT / "tests/fixtures/parcel", demo / "parcel")
    # Reuse the test interpreter's dependencies, but install the distribution and its actual
    # command launchers in a fresh prefix away from the source tree.
    # 复用测试解释器的依赖，在源目录之外的新位置安装发行包和实际命令行入口。
    prefix = base / "install"
    subprocess.run(
        [*pip, "install", "--no-index", "--no-deps", "--ignore-installed", "--prefix", str(prefix), str(wheel)],
        cwd=demo, check=True,
    )
    scheme = sysconfig.get_paths(vars={"base": str(prefix), "platbase": str(prefix)})
    env = {**os.environ, "PYTHONPATH": scheme["purelib"], "PYTHONNOUSERSITE": "1"}
    scripts = Path(scheme["scripts"])

    def invoke(command, *args):
        launcher = scripts / (command + ".exe" if os.name == "nt" else command)
        subprocess.run([str(launcher), *args], cwd=demo, env=env, check=True)

    for command in ("pivotbench-replay", "pivotbench-stream", "pivotbench-benchmark"):
        invoke(command, "--help")
    invoke("pivotbench-replay", "--suite", "parcel/suite.yaml", "--episodes", "parcel/episodes.jsonl",
           "--output-dir", "report")
    script = """
import json
import sys
from datetime import datetime, timedelta
from importlib.metadata import version
from pathlib import Path

import pivotbench
from pivotbench.common.utils import get_timestamp
from pivotbench.report.progress import compare_suites

assert Path(pivotbench.__file__).parents[1] == Path(sys.argv[1])
assert version("pivotbench") == pivotbench.__version__ == sys.argv[2]
assert datetime.fromisoformat(get_timestamp()).utcoffset() == timedelta(0)
report = json.loads(Path("report/benchmark_report.json").read_text(encoding="utf-8"))
assert report["package_version"] == pivotbench.__version__
assert report["suite_version"] == "1.0.0"
assert report["report_schema_version"] == "1.0.0"
assert report["aggregate"]["success_rate"] == 0.5
assert report["aggregate"]["event_completion_rate"] == 0.75
assert report["episodes"][1]["first_incomplete_stage"] == "delivery"
comparison = compare_suites(report, report)
assert comparison["n_pairs"] == 2
assert comparison["delta_common_completion"] == 0
"""
    subprocess.run([sys.executable, "-B", "-c", script, scheme["purelib"], __version__],
                   cwd=demo, env=env, check=True)
