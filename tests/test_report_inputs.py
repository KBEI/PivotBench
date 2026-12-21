"""A label identifies an input slot. It does not change a report's provenance.

标签只标识输入位置，不改变报告来源。
"""

import json
from pathlib import Path

import pytest

from pivotbench.report import load_agent_reports, load_report


@pytest.fixture
def report_file(tmp_path):
    path = tmp_path / "试验 O'Brien" / "benchmark_report.json"
    path.parent.mkdir()
    path.write_text('{"baseline_id":"a","episodes":[]}', encoding="utf-8")
    path.with_suffix(".md").write_text("# Report", encoding="utf-8")
    return path


@pytest.mark.parametrize("suffix", [".md", ".json"])
@pytest.mark.parametrize("quote", ["", '"', "'"])
def test_pasted_paths(report_file, suffix, quote):
    path = f"  {quote}{report_file.with_suffix(suffix)}{quote}  "
    assert load_report(path)["baseline_id"] == "a"


def test_refuse_wrong_file_and_empty_input(report_file):
    for name in (" ", '""', "episodes.jsonl", "unrelated.txt"):
        with pytest.raises(ValueError, match="path"):
            load_report(name)
    report_file.write_text("[]", encoding="utf8")
    with pytest.raises(ValueError, match="episodes"):
        load_report(report_file)


def test_duplicate_paths_are_checked_before_scores(report_file, monkeypatch):
    monkeypatch.chdir(report_file.parent)
    for alias in (report_file, report_file.name, Path("benchmark_report.md"), '"./benchmark_report.md"'):
        with pytest.raises(ValueError, match="second: same report file as first"):
            load_agent_reports({"first": report_file, "second": alias})


def test_hard_links_are_the_same_report(report_file):
    alias = report_file.with_name("linked.json")
    try:
        alias.hardlink_to(report_file)
    except OSError as exc:
        pytest.skip(f"Hard links unavailable on this filesystem: {exc}")
    with pytest.raises(ValueError, match="same report file"):
        load_agent_reports({"a": report_file, "b": alias})


def test_distinct_files_may_have_identical_scores(report_file):
    other = report_file.with_name("other.json")
    expected = {"baseline_id": "b", "episodes": []}
    other.write_text(json.dumps(expected), encoding="utf-8")
    rows = load_agent_reports({"first": report_file, "second": other})
    assert rows["first"]["baseline_id"] == "a"
    assert rows["second"] == expected
