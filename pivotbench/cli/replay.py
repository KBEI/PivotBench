"""Replay validated episode logs without constructing a runtime environment.

离线回放已验证的回合日志，无需创建运行环境。
"""

import argparse
from dataclasses import replace
from pathlib import Path

import yaml

from pivotbench.benchmark import evaluate_suite
from pivotbench.cli.records import json_lines
from pivotbench.cli.scoring import add_scoring_options, scoring_options
from pivotbench.core.evidence import has_self_reported_credit
from pivotbench.core.exceptions import ConfigError
from pivotbench.report.files import write_suite_reports
from pivotbench.suite import load_suite


def main(argv=None):
    """Replay JSONL episode records against a suite and write evaluation reports.

    按套件回放逐回合的 JSONL 记录并写入评测报告。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--scenario-set-root", help="Scenario set directory, manifest or registered name")
    parser.add_argument("--episodes", type=Path, required=True, help="JSONL with scenario_id, seed, events")
    parser.add_argument("--output-dir", type=Path, required=True)
    add_scoring_options(parser)
    args = parser.parse_args(argv)
    try:
        suite = load_suite(args.suite, scenario_set_root=args.scenario_set_root, **scoring_options(args))
    except (ConfigError, OSError, ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    if suite.interface is None:
        suite = replace(suite, interface="replay")
    records = {}
    try:
        with args.episodes.open(encoding="utf-8") as stream:
            for line_number, episode in json_lines(stream):
                if (not isinstance(episode, dict) or not isinstance(episode.get("scenario_id"), str)
                        or type(episode.get("seed")) is not int or not isinstance(episode.get("events"), list)):
                    parser.error(f"Invalid episode at line {line_number}")
                stats = episode.get("tool_stats")
                if stats is not None and not isinstance(stats, dict):
                    parser.error(f"Invalid tool_stats at line {line_number}")
                if has_self_reported_credit(episode):
                    parser.error(f"Unverified source at line {line_number}")
                key = (episode["scenario_id"], episode["seed"])
                if key in records:
                    parser.error(f"Duplicate episode: {key}")
                records[key] = episode["events"]
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    def evidence(scenario_id, seed):
        key = (scenario_id, seed)
        if key not in records:
            parser.error(f"Missing episode: {key}")
        return records.pop(key)

    try:
        traces = evaluate_suite(suite, evidence)
    except (ConfigError, ValueError, OSError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    if records:
        parser.error(f"Unexpected episodes: {list(records)}")
    try:
        write_suite_reports(args.output_dir, traces, suite, input_files=(args.episodes, suite.origin))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
