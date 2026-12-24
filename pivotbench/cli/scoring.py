"""Shared options for scoring standalone evidence. 独立回放和冻结共用的计分选项。"""

import argparse

from pivotbench.core.credits import scoring_overrides


def add_scoring_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("Standalone replay and freezing | 独立回放与冻结")
    group.add_argument("--event-order", choices=("ordered", "unordered"),
                       help="Override event matching order. | 覆盖事件匹配顺序。")
    goal = group.add_mutually_exclusive_group()
    goal.add_argument("--allow-goal-only-success", action="store_true", default=None,
                      help="Accept an independently verified goal. | 允许仅凭已核验的目标成功。")
    goal.add_argument("--no-allow-goal-only-success", dest="allow_goal_only_success",
                      action="store_false", default=None,
                      help="Require a complete path. | 要求完整路径。")


def scoring_options(args: argparse.Namespace) -> dict[str, str | bool]:
    return scoring_overrides(args.event_order, args.allow_goal_only_success)
