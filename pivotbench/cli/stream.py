"""Score interleaved validated events from a UTF-8 JSONL file or standard input.

从 UTF-8 JSONL 文件或标准输入读取已验证事件并计分，允许多个回合交错输入。
"""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import sys

import yaml

from pivotbench.benchmark import evaluate_stream
from pivotbench.cli.records import json_lines
from pivotbench.cli.scoring import add_scoring_options, scoring_options
from pivotbench.suite import load_suite
from pivotbench.core.exceptions import ConfigError
from pivotbench.report.files import write_suite_reports


def main(argv=None):
    """Read events and end markers and report completed episodes in suite order.

    逐条接收事件和回合结束标记，按套件顺序生成报告。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--scenario-set-root", help="Scenario set directory, manifest or registered name")
    parser.add_argument("--input", type=Path, help="JSONL event/end records, default: standard input")
    parser.add_argument("--output-dir", required=True, type=Path)
    add_scoring_options(parser)
    args = parser.parse_args(argv)
    try:
        suite = load_suite(args.suite, scenario_set_root=args.scenario_set_root, **scoring_options(args))
        inputs = [suite.origin]
        if suite.interface is None:
            suite = replace(suite, interface="replay")
        if args.input is None or args.input == Path("-"):
            source = nullcontext(sys.stdin)
        else:
            inputs.append(args.input)
            source = args.input.open(encoding="utf-8")
        with source as lines:
            traces = evaluate_stream(suite, (item for _, item in json_lines(lines)))
        write_suite_reports(args.output_dir, traces, suite, input_files=inputs)
    except (ConfigError, OSError, ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
