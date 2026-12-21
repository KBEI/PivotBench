"""Persisted reports and evidence must accept the same JSON grammar.

持久化报告和证据记录应采用相同的 JSON 解析规则。
"""

from io import StringIO

import pytest

from pivotbench.cli.records import json_lines
from pivotbench.common.io import read_json, write_json
from pivotbench.report.files import load_agent_reports, load_report


@pytest.mark.parametrize("field", [
    '"success":false,"success":true',
    '"score":1e400', '"score":NaN', '"score":-Infinity',
    r'"name":"\ud800"',
])
def test_ambiguous_episode_rejected_by_all_readers(tmp_path, field):
    path = tmp_path / "report.json"
    text = '{"episodes":[{' + field + '}]}'
    path.write_text(text, encoding="utf-8")
    for reader in (read_json, load_report):
        with pytest.raises(ValueError):
            reader(path)
    with pytest.raises(ValueError):
        load_agent_reports({"first": path})
    with pytest.raises(ValueError, match="line 2"):
        list(json_lines(StringIO("\n" + text)))


def test_common_json_writer_preserves_valid_file(tmp_path):
    path = tmp_path / "report.json"
    doc = {"episodes": [{"success": False, "steps": 0, "tag": "学术"}]}
    write_json(path, doc)
    with pytest.raises(ValueError):
        write_json(path, {"score": float("inf")})
    assert load_report(path) == doc
