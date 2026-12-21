"""Standalone scenario and resource description API.

独立场景与资源描述接口。
"""

from .compose_catalog import load_compose_catalog
from .sets import ScenarioSet, load_scenario_set
from .resources import ResourceCatalog, ResourceDescriptor, ResourceRef, ResourceSource, load_catalog
from .source import ScenarioSpec, load_scenario

__all__ = [
    "ResourceCatalog", "ResourceDescriptor", "ResourceRef", "ResourceSource",
    "ScenarioSet", "load_scenario_set", "ScenarioSpec", "load_catalog", "load_compose_catalog", "load_scenario",
]
