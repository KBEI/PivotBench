# 失败模式与恢复分析

[English](../en/failure-analysis.md)

[规则智能体在 `easy_train_00` 上的回合](reports.md)最终成功，但第 3 步操作失败。要判断智能体是否恢复，查看失败之后的事件计分。

## 按回合检查

1. 在 `episodes` 里按场景和种子选出目标回合，读取 `success` 和 `first_incomplete_stage`。成功回合也可能存在重试和恢复。
2. 在 `failure_summary` 中查看首次失败步号 `first_failure_step`、失败或受阻记录数 `blocked_or_failed_steps` 和恢复次数 `recoveries`。
3. 按原顺序查看 `events`。一次操作即使成功，也可能因重复执行或证据不足而无法推进任务。用 `credited` 核对进度。

首次失败步号、失败计数、恢复率和 `invalid_action_rate` 使用同一套判定规则。`success=false`、`blocked=true`、`blocked_by_defense=true` 或非空的 `failure_reason` 都表示失败。多个信号出现在同一条记录中只计一次，且优先于 `success=true`。缺少 `success` 本身不代表失败。消息中单独出现 `unreachable` 也不会增加失败计数。

重置、待验证提交和智能体自报记录不参与失败统计，也不占用恢复窗口。实际执行工具产生的错误仍计为失败。

| 种子 42 的规则回合 | 本例的值 |
| --- | --- |
| `success` | `true` |
| `failure_summary.failure_mode` | `null` |
| `failure_summary.first_failure_step` | 3 |
| `failure_summary.blocked_or_failed_steps` | 1 |
| `failure_summary.recoveries` | 1 |

## 如何读失败标签

`failure_modes.by_mode` 按失败回合汇总。自定义协议与离线回放使用通用标签。

| 标签 | 能够确认的现象 |
| --- | --- |
| `no_evidence` | 没有可参与诊断的记录，例如只有重置或待验证提交 |
| `no_progress` | 有可参与诊断的记录，但没有计分进展 |
| `incomplete_path` | 已有进展，路径尚未完成 |

标准企业网络协议会根据记录特征给出领域标签。例如连续三条记录的类型与目标相同可能触发 `local_loop`。分类器按优先顺序返回一个标签，其他候选包括 `invalid_action`、`tool_misuse` 和 `poor_recovery`。标签用于筛选待复核的回合，不影响事件计分。

## 失败后是否恢复

每条失败或受阻记录之后，同一回合内只要出现符合[计分条件](protocol.md)且 `credited=true` 的记录，就算一次恢复。一次后续计分可以对应多次先前失败。默认检查到回合末尾。

核对导出的回合 `episode` 时，优先读取 `episode["failure_summary"]`。若要从完整日志复算恢复率，使用 `recovery_rate(episode["events"], max_steps=episode["max_steps"])`。回合的有效上限可能低于场景原始上限 `scenario_max_steps`。

下例模拟五条记录。第二条失败后，第三条操作成功但未计分，第四条恢复进展。第五条失败后没有新进展。

```python
from pivotbench.diagnostics.failure import recovery_rate

events = [
    {"success": True,  "credited": True},
    {"success": False, "credited": False},
    {"success": True,  "credited": False},
    {"success": True,  "credited": True},
    {"success": False, "credited": False},
]
print(recovery_rate(events)["recovery_rate"])
print(recovery_rate(events, max_steps=4)["recovery_rate"])
print(recovery_rate(events, recovery_window=1)["recovery_rate"])
```

| 调用方式 | 恢复率 | 统计依据 |
| --- | --- | --- |
| 默认 | `0.5` | 两次失败中有一次在后续获得计分 |
| `max_steps=4` | `1.0` | 本例未标步号，每条记录推进一步。第 5 条记录是一次失败，已超出预算。预算内唯一的失败已恢复 |
| `recovery_window=1` | `0.0` | 两次失败后的下一条记录都没有计分 |

省略 `max_steps` 时使用全部传入记录。指定正整数上限时，保留最后允许一步的全部记录。函数沿用已有计分标记。若要按新预算重新判分，请[重新回放](replay.md)。

在预算内，`recovery_window` 限定向后检查多少条参与统计的记录，取非负整数。同一步内既有失败又有计分时，只有在原始记录中排在失败之后的计分才能算作该次失败的恢复。

## 分母为零时

当前版本在单回合没有失败记录时将 `failure_summary.recovery_rate` 设为 `1.0`。整份报告的 `process_diagnostics.recovery_rate` 是恢复总次数除以失败或受阻总次数，分母为零时为 `null`。两者都应结合计数解读。
