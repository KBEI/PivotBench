# 任务、阶段与事件分析

[English](../en/process-diagnostics.md)

沿用[第一份评测报告](reports.md)中 `easy_train_00` 的规则智能体结果。五个回合都完成了任务，种子 42 的回合用了 10 步完成 8 项要求。多出的两步发生在哪个阶段？

## 任务层面

在 `benchmark_report.json` 的 `episodes` 中，按 `scenario_id` 和 `seed` 找到对应回合。用 `selected_path_id` 选取 `path_progress` 中的计分路径。

| 字段 | 种子 42 | 含义 |
| --- | --- | --- |
| `success` | `true` | 任务完成 |
| `completed` / `required` | 8/8 | 计分路径上的全部要求已满足 |
| `steps` | 10 | 智能体做了 10 次决策 |

当 `success_reason` 为 `goal_only` 时，任务已成功，但路径未完成。比较两个回合时，先核对[计分规则](protocol.md)、计分路径和要求总数。

## 阶段层面

`stage_completion` 记录各阶段的完成比例，`first_incomplete_stage` 标记首个未完成阶段。本回合四个阶段的完成率都是 100%，最终状态为 `done`。按计分发生的步号展开，能看到两个阶段各多用了一步。

| 阶段 | 必需事件数 | 获得计分的步号 | 未计分的步号 |
| --- | ---: | --- | --- |
| 环境发现 | 3 | 1、2、4 | 3 |
| 初始访问 | 3 | 5、6、7 | — |
| 横向移动 | 1 | 8 | — |
| 达成目标 | 1 | 10 | 9 |

查看套件汇总时，`process_diagnostics.stage_episodes` 给出各阶段的回合数。`stop_counts` 包含已完成的回合。只分析失败回合时，先筛选 `success=false`。

## 事件层面

沿着 `events` 查看 `success` 和 `credited`。第 3 步操作失败，进度停在 2/8。第 4 步获得计分，进度恢复。第 9 步操作成功，但最后一项要求直到第 10 步才满足。

查看所选路径的 `missing_event_ids` 可找到未满足的要求。无序模式下，对照 `credited_indices` 与 `credited_positions`，可查明每条计分记录满足了哪一项要求。按 `step` 对照相关记录，再用[失败与恢复分析](failure-analysis.md)判断是否出现过失败，以及之后是否恢复了进展。
