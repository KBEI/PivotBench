"""Offline catalog binding and structured coordinate regression tests.

离线检查动作目录绑定和结构化坐标。
"""

import pytest

from pivotbench.actions.catalog import ActionCatalog
from pivotbench.core.exceptions import ConfigError
from pivotbench.envs.enterprise.structured_actions import StructuredActionCodec


def _codec(templates):
    return StructuredActionCodec(nodes={"alpha": {}}, benchmark={}, benchmark_actions=templates)


@pytest.mark.parametrize("kind_key", ["type", "tool_name", "action_type"])
def test_equal_public_fields_do_not_cross_action_kinds(kind_key):
    catalog = ActionCatalog([
        {"type": "enumerate", "target": "alpha", "success": False},
        {"type": "submit_goal", "target": "alpha", "success": True},
    ])
    request = {kind_key: "submit_goal", "parameters": {"target": "alpha", "success": False}}
    by_name = catalog.action_from_tool_call(request)
    assert by_name.tool_name == "submit_goal"
    assert by_name.parameters == catalog.action_from_id(1).parameters
    assert by_name.parameters["success"] is True
    assert catalog.action_from_tool_call({"action_id": "1"}) == catalog.action_from_id(1)
    assert catalog.action_from_tool_call({"action_id": 0, "parameters": {"success": True}}) == catalog.action_from_id(0)
    assert catalog.action_from_tool_call({**request, "action_id": 1}) == catalog.action_from_id(1)
    with pytest.raises(ConfigError, match="action_id"):
        catalog.action_from_tool_call({**request, "action_id": 0})


def test_unmatched_kind_or_fields_never_inherit_template_hints():
    catalog = ActionCatalog([{"type": "enumerate", "target": "alpha", "success": True}])
    unmatched = catalog.action_from_tool_call({"type": "submit_goal", "target": "alpha"})
    assert unmatched.tool_name == "submit_goal"
    assert "success" not in unmatched.parameters
    changed = catalog.action_from_tool_call(
        {"action_id": 0, "type": "enumerate", "target": "other", "success": True}
    )
    assert changed.parameters == {"target": "other"}


@pytest.mark.parametrize("bad_id", [-1, 1, 0.5, False, "invalid"])
def test_invalid_catalog_id_cannot_bind_an_unrelated_template(bad_id):
    catalog = ActionCatalog([{"type": "wait", "success": True}])
    with pytest.raises(ConfigError, match="action_id"):
        catalog.action_from_tool_call({"action_id": bad_id, "type": "wait"})


@pytest.mark.parametrize("kind_key", ["type", "tool_name", "action_type"])
def test_nested_and_flat_templates_produce_identical_distinct_coordinates(kind_key):
    paths = ["/", "/health"]
    flat = [{"type": "http_request", "target": "alpha", "path": path} for path in paths]
    nested = [{kind_key: "http_request", "parameters": {"target": "alpha", "path": path}} for path in paths]
    codec = _codec(nested)
    codec.assert_action_semantics()
    coords = [codec.indices_from_template(t) for t in nested]
    assert coords == [codec.indices_from_template(t) for t in flat]
    assert coords[0] == codec.indices_from_template({"type": "http_request", "target": "alpha"})
    assert coords[0] != coords[1]
    for coord, path in zip(coords, paths):
        action, _, error = codec.action_from_indices(coord)
        assert error is None
        assert action.parameters["path"] == path


def test_legacy_tie_break_reads_normalized_metadata():
    templates = [
        {"type": "http_request", "parameters": {"target": "alpha", "path": "/", "success": flag}}
        for flag in (False, True)
    ]
    codec = _codec(templates)
    assert codec.semantic_conflicts()
    action, _, error = codec.action_from_indices(codec.indices_from_template(templates[0]))
    assert error is None
    assert action.action_id == 1


def test_wait_does_not_match_a_differently_named_action_alias():
    codec = _codec([
        {"tool_name": "http_request", "parameters": {"target": "alpha", "path": "/"}},
        {"action_type": "wait"},
    ])
    action, _, error = codec.action_from_indices(codec.indices_from_template({"type": "wait"}))
    assert error is None
    assert action.tool_name == "wait"
    assert action.action_id == 1
