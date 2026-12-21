# 离线回放

[English](../en/replay.md)

离线回放按任务定义对已验证的事件重新计分。批量回放和流式回放使用同一套[计分规则](protocol.md)，报告按套件中的回合顺序排列。

## 输入格式

两个命令都用 `--suite` 指定回放套件，用 `--output-dir` 指定报告目录。输入采用 UTF-8 编码的 JSONL。

| 命令 | 输入 | 每行内容 |
| --- | --- | --- |
| `pivotbench-replay` | `--episodes` | 一个完整回合，包含 `scenario_id`、`seed` 和事件数组 `events` |
| `pivotbench-stream` | `--input`，省略时读取标准输入 | 一条消息，包含 `scenario_id`、`seed` 和 `kind` |

`scenario_id` 为字符串，`seed` 为整数。两者共同标识套件中的一个回合。

- **按回合输入**　每个回合恰好一行，事件按原始顺序排列。
- **按消息输入**　`kind` 为 `event` 时，`event` 字段存放一条事件记录。不同回合的消息可以交错，同一回合内保持原始顺序。每个回合以一条 `kind` 为 `end` 的消息结束，空回合也需要结束标记。

## 计分与预算

回放根据事件的布尔字段 `success` 和任务要求重新匹配。只有 `success=true` 的记录才可能计分，原有的 `credited` 和匹配索引不参与判定。回放拒绝将 `self_reported_events_credit` 或 `tool_stats.self_reported_events_credit` 标为真的输入。批量模式检查回合和事件，流式模式检查事件。

`step` 是决策步号，从 1 开始，重置可用 0。按步号非递减的顺序保留记录。同一步产生多条记录时，填写相同的步号。缺少步号时，框架按记录顺序推算。

报告保留预算外的事件。进度、得分与[失败和恢复统计](failure-analysis.md)只使用有效预算内的记录。复核结果时，使用原任务定义、预算和权重。
