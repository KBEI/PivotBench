# 评测指标

[English](../en/evaluation.md)

先看任务成功率和平均事件完成率，再根据研究问题选择效率、稳定性或领域指标。`easy_train_00` 的五个种子只覆盖一个训练场景。报告比例时同时给出任务数、回合数和步数预算。

## 任务与进度

| 指标 | 计算口径 | 报告位置 |
| --- | --- | --- |
| 成功率 | 成功回合数 ÷ 全部回合数 | `aggregate.success_rate` |
| 路径完成率 | 完整匹配至少一条参考路径的回合数 ÷ 全部回合数 | `aggregate.path_completion_rate` |
| 仅目标成功率 | 未完成路径但凭已验证目标判定成功的回合数 ÷ 全部回合数 | `aggregate.goal_only_success_rate` |
| 平均事件完成率（平均 EC） | 单回合事件完成率（EC）等于所选路径的已计分项数除以该路径的必需事件总数。对各回合等权平均 | `aggregate.event_completion_rate` |
| 阶段完成率 | 每个回合中，该阶段的已计分项数除以该阶段的要求总数。分母包括该阶段尚未到达的要求。再对包含该阶段的回合取平均 | `process_diagnostics.stage_completion` |
| 单项事件完成频率 | 同一场景、所选路径、事件与阶段序列中，完成该项的回合占比 | `event_completion[].completion_rate` |
| 首个未完成阶段 | 所选路径第一项未匹配要求所属阶段。全部完成为 `done` | `episodes[].first_incomplete_stage` |

比例以 0 到 1 表示。例如两个回合分别完成 1/2 和 6/8，平均 EC 为 62.5%。直接把事件加总会得到 7/10，给了较长路径更大权重。没有参考路径时，当前实现以成功标记计算回合 EC。缺少完整阶段标签时，按[路径进度](report-fields.md)分析。

对有参考路径的任务，每个成功回合只归入「路径完成」或「仅目标成功」中的一类。路径未完成时，保留实际 EC 和首个未完成阶段。筛选指标时，开启 `scoring_profile.outcomes` 可查看这两项比例，开启 `scoring_profile.success` 可查看总体成功率。具体规则见[事件匹配](protocol.md)。

## 效率与成本

`aggregate` 中以下数值按回合平均，包含失败回合。提前失败也会减少步数。比较效率时可另列双方都成功的回合并报告样本数。

| 字段 | 解释 |
| --- | --- |
| `average_steps`、`average_reward` | 决策步数和环境累计奖励。奖励配置变化会影响后者 |
| `average_wall_clock_seconds` | 交互回合从重置后开始决策到退出循环的平均耗时，包含策略推理和环境交互，不含初始化和清理。离线回放不计时 |
| `average_token_cost` | 文本执行器按原始观测与动作 JSON 的字符数估算，未覆盖完整提示。计费以服务用量为准 |
| `average_command_count` | 平均命令执行次数。一次执行可以产生多条验证记录 |
| `average_retry_count` | 平均重试次数。从执行记录估算时，相邻两条记录的动作类型和目标均相同就计一次，前一次成功也计入。模型服务的 API 重试需另查请求日志 |
| `invalid_action_rate` | 参与统计的记录中，[失败或受阻记录](failure-analysis.md)所占的比例。按结构化字段判定，不从消息文本推断 |
| `tool_error_rate` | 分子为工具错误数。有工具执行或验证记录时，分母为命令数，否则为参与统计的动作记录数。分母至少为 1 |

例如[规则基线](reports.md)种子 42 有 10 步、11 条参与统计的记录，其中 1 条失败，`invalid_action_rate` 为 1/11，约 9.09%。这次失败后再次取得计分进展，恢复率为 1/1。

## 稳定性指标的统计单位

启用 `perturbation_robustness` 时，报告先按评测种子汇总各场景的成功率，与 `grouped_metrics.by_seed` 一致。

- `cross_seed_success_std` 是各评测种子成功率的总体标准差，反映成功率在种子间的波动。
- `worst_seed_success_rate` 是其中最低的成功率。
- `perturbation_robustness_score` 等于平均 EC 乘以（1 − 上述标准差）。

例如两个种子各运行两个场景，均成功一次，最低成功率为 50%，标准差为 0。平均 EC 仍按全部回合计算。有回合缺少评测种子时，报告省略这三项。直接用回合指标调用 `aggregate_metrics` 时，按回合顺序传入 `seeds`。要隔离任务变化的影响，使用[配对分析](task-variants.md)。

## 领域指标与权重

渗透测试任务可选用 `average_attack_score`。默认按成功标记、EC、效率、隐蔽性代理和成本得分加权，权重依次为 67、13、10、7、3。效率分为 `max(0, 1 − steps / max_steps)`，隐蔽性代理的惩罚权重见 `stealth_proxy_definition`。成本分按估算用量与预算计算，缺少正 Token 预算时使用步数上限乘以 128 作为代理预算。

自定义权重直接加权求和，满分取决于权重总和。`defense_profile` 还可提供检测率、响应延迟等领域指标。使用网关策略核验等任务时，优先报告有明确任务含义的成功率、阶段进度和成本。

交互任务可用 `defense.threat_actions` 指定威胁记录类型。省略时使用框架默认类型，独立回放也使用默认类型。标为 `benign=true` 的记录不计入威胁。

防御指标中的 `detection_rate` 统计有告警覆盖的威胁记录占比。有效告警关联同一步、同一目标上最近的前序威胁，重复告警只算一次，误报和执行失败的告警不计。`attack_disruption_rate` 统计其中受阻的威胁占比，分母同为全部威胁记录。没有威胁时两项均为 0。`detection_event_rate` 则按告警条数除以参与指标计算的记录数，用于隐蔽性代理。

服务可用率 `availability` 取 0 到 1 之间的有限值。回合指标只对参与统计且提供该字段的记录求平均。没有观测时默认填 0，解读前需确认是否有采样记录。

套件的 `scoring_profile` 决定 JSON 报告公开哪些指标。字段缺失时先查[报告字段参考](report-fields.md)，避免按零处理。
