# 离线回放

[English](../en/replay.md)

独立任务定义参考路径和证据条件，实验决定事件匹配顺序与成功条件。批量回放和流式回放使用同一套[计分规则](protocol.md)，报告按套件中的回合顺序排列。

## 试用两项计分配置

以下独立示例用模拟记录演示参考路径 A → B → C → D，D 代表经独立验证的最终结果。实际回放时，记录提供方应先核验结果，再标记证据的验证状态。

```python
from pivotbench.benchmark import TaskSpec, replay

task = TaskSpec.from_dict({
    "scenario_id": "letters",
    "validation": {
        "required_events": [{"type": key, "event_id": key} for key in "ABCD"],
    },
})
for sequence in ("ACBD", "AD", "ABC"):
    records = [{"type": key, "success": True, "verified": True} for key in sequence]
    episode = replay(
        task, records, max_steps=4, event_order="unordered", allow_goal_only_success=True,
    ).to_dict()
    path = episode["path_progress"][episode["selected_path_id"]]
    print(sequence, episode["success"], episode["success_reason"],
          episode["metrics"]["event_completion_rate"], path["missing_event_ids"])
```

```text
ACBD True path_completed 1.0 []
AD True goal_only 0.5 ['B', 'C']
ABC False None 0.75 ['D']
```

第一个回合的 `events` 保留 A → C → B → D，`credited_indices` 依次为 `[0, 2, 1, 3]`。第二个回合中，D 证明目标已达成，缺失项仍为 B 和 C。把 `event_order` 改为 `"ordered"` 或把 `allow_goal_only_success` 改为 `False`，可对照[四种计分组合](protocol.md)核对结果。

## 从命令行切换计分规则

`pivotbench-replay`（也可写作 `pivotbench-benchmark replay`）、`pivotbench-stream` 和独立回放套件的 `pivotbench-benchmark --freeze-instances` 共用以下选项。

| 选项 | 本次运行的效果 |
| --- | --- |
| `--event-order ordered` 或 `--event-order unordered` | 按顺序或按任意顺序匹配 |
| `--allow-goal-only-success` | 可凭独立核验的目标判定成功 |
| `--no-allow-goal-only-success` | 必须完成一条完整路径 |

最后两个开关互斥。省略的选项按[配置优先级](protocol.md)继承。例如，以下命令按任意顺序匹配，但要求完成整条路径。

```bash
pivotbench-replay --suite suite.yaml --episodes episodes.jsonl --output-dir reports/unordered --event-order unordered --no-allow-goal-only-success
```

可在报告的 `episodes[]` 中核对每个回合实际采用的 `event_order` 和 `allow_goal_only_success`。新冻结的独立任务会保存两项生效值和 `validation.scoring_frozen: true`。回放时若覆盖值与冻结值不同，框架会报错。需要切换规则时，请从原始套件重新冻结到新目录。

旧快照可能没有冻结标记。请保留原目录结构，用 `suite.yaml` 回放。框架通过实例路径定位 `manifest.yaml`，核对任务、种子、文件和计分规则。即使把入口复制或改名为 `replay.yaml`，仍不能传入 `task_loader` 替换已冻结的实例。单独复制的旧任务文件无法表明它来自冻结快照。

## 迁移旧任务和跨版本交换

把计分开关写在任务根部或某一条具名路径内会报错。一个实验中的同一个回合使用一套计分规则，所有参考路径共用这套规则。独立任务如有额外的顶层描述字段，建议在套件中显式设置 `interface: replay`。

如果旧版手写独立任务在 `validation` 中指定了 `unordered` 或启用了仅目标成功，加载时会提示迁移。将 `event_order` 和 `allow_goal_only_success` 从任务中移到[套件文件](collections/suite-reference.md)顶层的 `validation`，或改由 Python 或命令行传入。任务中保留 `required_events` 或 `reference_paths` 及对应的证据条件。旧文件显式写出的默认值 `ordered` 和 `false` 仍可读取。

`TaskSpec.to_dict()` 导出使用默认规则的普通未冻结任务时，省略两个计分选项。若脚本用 `task.with_scoring_policy(event_order="unordered")` 创建了采用非默认规则的副本，导出该副本会保留两项生效值，并将 `validation.reference_paths` 写为 `{schema_version: '1.0.1', paths: [...]}`。1.0.0 会拒绝加载这种格式。

回放非默认规则的任务、分析对应[报告](report-fields.md)时，请使用 **PivotBench 1.1.0 或更高版本**。独立任务冻结清单中只要有任务使用非默认规则，清单版本即为 `1.0.1`。全部使用默认规则时，保留路径列表和清单版本 `1.0.0`。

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

回放将输入记录中的 `milestone_reward` 移至 `reported_milestone_reward`，仅供追溯。该字段不能用作匹配条件，也不计入 `total_reward`。若同一条记录中两个字段同时存在且取值不同，回放会报错。交互评测仍在实际发奖的步骤保留原始 `milestone_reward`。

例如，一条 A 记录原先获得 3 分，回放后在新的回合中重新结算并获得 1 分。原来的 3 分移入 `milestone_reward_history`，本次 `milestone_reward` 为 1。再次回放时，历史列表仍为 `[3]`，`reported_milestone_reward` 为 1。历史列表是保留字段，不能作为匹配条件。金额必须为有限数值。

无参考路径时，结算会复用已校验的日志前缀。未参与本次发奖的后置记录若带有历史金额，日志会将它保存在 `reported_milestone_reward` 中。例如，后置记录 B 带有 7 分的旧奖金，本次既不会支付这 7 分，也不会把它标为新奖金。

底层逐步结算若未声明参考路径，普通里程碑按事件类型和目标去重。省略计分选项、显式填写两个默认值或只带无关标签的结果一致。带路径的日志导入无路径回合后，原 `credited_event_id` 不参与去重。例如，类型和目标相同的 A、A 各带一个旧编号，奖金为 2 时两步分别获得 2、0。按原路径 A → A 结算时，两个位置仍可分别获奖。区分字符串目标与数字或空值，数值 `1` 和 `1.0` 表示同一目标。

带参考路径的普通任务在回合中可以交替使用省略项和等价的显式默认值。实际计分规则仍须保持一致，带版本的路径导出仍须明确给出两项配置。对非空数组目标，重试次数、尝试摘要和无路径奖励按元素比较。Python 元组与对应的 JSON 数组等价，布尔值与数字分开处理。

`step` 是决策步号，从 1 开始，重置可用 0。按步号非递减的顺序保留记录。同一步产生多条记录时，填写相同的步号。缺少步号时，框架按记录顺序推算。

`replay`、`evaluate_suite` 和 `evaluate_stream` 逐条校验并更新匹配进度，每个回合结束时生成一次完整快照。处理长日志时，若只需偶尔读取中间进度，可逐条调用 `Episode.append`，在需要时读取 `episode.result`。详见 [Python 接口](api.md)。

报告保留预算外的事件。进度、得分与[失败和恢复统计](failure-analysis.md)只使用有效预算内的记录。复核结果时，使用原任务定义、计分选项、预算和权重。
