"""Validate raw YAML mappings before merge resolution, including inline sources.

展开合并前校验 YAML 原始映射，包括内联合并源。
"""

import pytest

from pivotbench.common.config import load_yaml, parse_cli_overrides
from pivotbench.common.io import read_yaml
from pivotbench.scenario.yaml_io import read_yaml as read_document
from pivotbench.suite import load_suite_file


@pytest.mark.parametrize("fields", [
    "max_steps: 2\nmax_steps: 7",
    "<<: {max_steps: 2, max_steps: 7}",
    "<<: [{max_steps: 2}, {max_steps: 3, max_steps: 7}]",
    "<<: {<<: {max_steps: 2, max_steps: 7}}\nmax_steps: 3",
    "<<: &base {max_steps: 2, 'max_steps': 7}",
    "<<: {max_steps: 2}\n<<: {max_steps: 7}",
])
def test_duplicate_keys_are_invalid_even_when_shadowed(tmp_path, fields):
    path = tmp_path / "suite.yaml"
    path.write_text("suite_id: clock\nscenarios: [clock.yaml]\n" + fields + "\n", encoding="utf-8")
    for read in (load_suite_file, read_document, read_yaml, load_yaml):
        with pytest.raises(ValueError, match="Duplicate key"):
            read(path)
    with pytest.raises(ValueError, match="Duplicate key"):
        parse_cli_overrides(["options=" + fields])


def test_source_precedence_and_local_overrides_survive_repeated_aliases(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("""first: &first {max_steps: 7, seeds: [1]}
second: &second {max_steps: 5, suite_version: "2"}
shared: &shared
  <<: [*first, *second]
  seeds: [2]
custom: {<<: *shared, max_steps: 3, '<<': literal}
other: {<<: *shared}
""", encoding="utf-8")
    expected = {"max_steps": 7, "seeds": [2], "suite_version": "2"}
    for read in (read_document, read_yaml):
        parsed = read(path)
        assert parsed["shared"] == parsed["other"] == expected
        assert parsed["custom"] == {**expected, "max_steps": 3, "<<": "literal"}


def test_yaml_entry_points_keep_distinct_empty_document_defaults(tmp_path):
    path = tmp_path / "empty.yaml"
    path.write_text("", encoding="utf-8")
    assert read_yaml(path) == {}
    assert read_document(path) is None
