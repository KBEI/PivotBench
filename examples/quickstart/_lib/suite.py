"""Load and verify the versioned quickstart suite selection.

加载并校验快速开始所选套件的版本和内容。
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

HERE = Path(__file__).resolve().parents[1]
SCENARIO_SET = HERE.parents[1] / "scenarios" / "enterprise-network-example"


def quickstart_suite():
    """Check the versioned selection against the original training suite.

    对照原始训练套件核对快速开始的版本和任务选择。
    """
    catalog = load_scenario_set(SCENARIO_SET)
    catalog.verify()
    selected = load_suite(HERE / "suite.yaml", scenario_set_root=catalog)
    training = load_suite(catalog.suite_path("easy/train"), scenario_set_root=catalog)
    original = tuple(row for row in training.scenarios if row.scenario_id == "easy_train_00")
    if len(original) != 1 or selected != replace(training, suite_id="quickstart", scenarios=original):
        raise ValueError("Quickstart no longer matches the official easy_train_00 training configuration.")
    return selected
