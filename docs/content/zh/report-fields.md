# 报告字段参考

[English](../en/report-fields.md)

以下路径以 `benchmark_report.json` 为准。`[]` 表示数组中的一条记录。第一次阅读可先跟随 [`easy_train_00` 报告示例](reports.md)。

只要有一个回合使用无序匹配或允许仅目标成功，`report_schema_version` 就为 `1.0.1`。全部使用默认规则时仍为 `1.0.0`。请使用 PivotBench 1.1.0 或更高版本读取新格式，旧版可能将无序匹配误算成有序前缀。

## 报告与分组

| 字段 | 用途 |
| --- | --- |
| `report_schema_version`、`package_version` | 报告格式版本、框架版本 |
| `scenario_set`、`suite_id`、`suite_version` | 场景集身份与套件版本。独立回放可能没有场景集身份 |
| `interface`、`execution_backend` | 接口与实际后端。`mixed` 时逐回合检查。旧记录缺少后端信息时，`execution_backend` 可能显示为 `unknown` |
| `baseline_id`、`difficulty` | 可选方法标识与难度。快速开始和网关示例均记录方法标识。比较时另存实际模型与策略版本 |
| `scoring_profile`、`attack_score_weights` | 输出指标组与综合分权重 |
| `aggregate` | 全部回合的汇总，见[评测指标](evaluation.md) |
| `episodes[]` | 逐回合记录，`episodes.jsonl` 中每行对应一个回合。回合未单独标注时，沿用报告提供的 `baseline_id` 和 `difficulty` |
| `family_summary` | 任务族数量、实例类型计数。`instances` 按回合计数 |
| `grouped_metrics` | `by_family`、`by_seed` 以及数据中存在的难度、划分、路径等分组 |

同一份报告中使用多种[计分规则](protocol.md)时，`grouped_metrics.by_scoring_policy` 会按事件顺序和成功条件分组，例如 `ordered/path_only` 和 `unordered/path_or_goal`。比较结果时请选择同一组。

## 一个回合

以下字段相对于 `episodes[i]`。例如 `episodes[i].metrics.event_completion_rate` 是一个回合的 EC。

自定义标签保存在 `metadata` 中。框架会把标准分组和比较字段也写到回合顶层。阶段完成率、停止位置和失败摘要由框架计算，不能在任务元数据中预填。交互评测的配置摘要和种子来自实际加载的配置。

加载旧任务时，若自定义元数据使用了 `event_order`、`allow_goal_only_success`、`path_completed`、`goal_achieved` 或 `success_reason`，框架会自动将这些同名字段移入 `metadata.legacy_metadata`。若该字段已存在，迁移时会将原值保存在 `metadata.legacy_metadata.legacy_metadata`。这些值仅用于描述。独立回放按[实验配置](protocol.md)或快照中冻结的规则计分。报告逐回合记录生效值和根据证据计算的结果。

| 字段 | 读法 |
| --- | --- |
| `scenario_id`、`instance_id`、`seed` | 对齐回合，某些记录没有实例标识 |
| `family_id`、`instance_kind` | 任务族和实例类别。缺少 `family_id` 时，分组与[退化分析](task-variants.md)统一使用 `scenario_id` 作为任务族标识 |
| `metadata.evaluation_protocol`、`metadata.evaluation_config_digest` | 交互任务的协议和加载后配置的摘要。缩短运行预算时还要单独核对 `max_steps`。独立回放不生成交互配置摘要 |
| `metadata.configuration_frozen`、`metadata.scenario_seed` | 是否加载了冻结实例，以及配置使用的种子。未冻结的配置需另行核对外部资源版本。重置种子见 `seed` |
| `interface`、`execution_backend`、`public_action_catalog` | 交互接口、执行后端及策略重置时是否收到目录 |
| `steps`、`max_steps` | 预算内已用步数和本回合的有效步数上限 |
| `measured_event_count` | `events` 开头实际参与测量的记录数，含重置记录。无参考路径或重建轨迹缺少预算时保留。重新分组时请保留此字段和完整日志，测量边界不能截断同一显式步号的多条记录 |
| `scenario_max_steps` | 场景原始上限，冻结实例取冻结时的值。场景未声明时取套件或加载配置的上限。独立回放使用回放预算 |
| `total_reward`、`success` | 累计奖励和任务结果 |
| `event_order`、`allow_goal_only_success` | 事件匹配顺序和是否允许仅凭已验证目标判定成功 |
| `path_completed` | 是否完成任一路径 |
| `goal_achieved` | 预算内是否有带 `verified: true` 的合格成功记录匹配任一路径的末项。关闭仅目标成功时，未声明 `type` 的合法末项（如 `{value: 7}`）也参与目标诊断 |
| `success_reason` | 有参考路径时，`path_completed` 优先于 `goal_only`。任务失败时为 `null` |
| `metrics`、`tool_stats` | 回合指标中的 `wall_clock_seconds` 统计决策循环。OpenTool 的 `tool_stats.wall_clock_seconds` 只累计工具运行时处理调用的耗时 |
| `selected_path_id`、`comparison_path_id` | 最终计分路径和预先指定的对照路径 |
| `path_progress[id]` | `completed`、`required`、`required_event_ids` 和路径 EC。仅当该路径全部完成时，其 `success` 才为真 |
| `path_progress[id].credited_indices` | 已匹配要求的索引，从 0 开始，按日志顺序与 `credited_positions` 一一对应 |
| `path_progress[id].missing_event_ids` | 按声明顺序排列的未匹配事件标识。若未指定 ID，使用路径名、冒号和从 0 开始的索引，如 `default:2` |
| `path_progress[id].goal_position` | 该路径首条已验证目标记录在日志中的位置，从 0 开始。未出现时为 `null` |
| `stage_completion`、`first_incomplete_stage` | 所选路径的阶段比例和首个未完成阶段。需要完整的阶段标注 |
| `failure_summary` | 失败模式、首次失败、失败或受阻记录数和恢复次数 |

## 一条记录

在 `episodes[i].events[j]` 中，`step` 是交互步号，`j` 是列表中的位置。`credited_positions` 指向从 0 开始的列表位置。一条决策可对应多条记录。

| 字段 | 读法 |
| --- | --- |
| `type`、`success` | 记录类型与操作结果。布尔值 `true` 是计分的必要条件。回合的 `success` 另行判断 |
| `blocked`、`blocked_by_defense`、`failure_reason` | 任一受阻标记为真或失败原因非空，都优先按[失败](failure-analysis.md)处理 |
| `provenance`、`scoring_eligible`、`verification_status` | 若存在，说明来源、计分资格与验证状态 |
| `credited`、`credited_event_id` | 是否推进最终选中路径、已匹配要求的标识 |
| `matched_required_event_index`、`next_required_event_index` | 从 0 开始的要求索引。只有有序模式提供下一个位置，全部完成时等于路径长度。判断计分应查看 `credited` |
| `path_credits` | 各路径在这条记录上匹配到的位置 |
| `milestone_reward` | 交互评测在当步发放的里程碑奖励。后续重新配对不会改写这笔奖励 |
| `reported_milestone_reward` | 导入记录中的历史奖励，仅供追溯。[离线回放](replay.md)不将其计入 `total_reward` |
| `milestone_reward_history` | 同一条记录重新结算并获得新奖金时，按从早到晚的顺序保存此前的金额。列表中的金额不再支付 |

## 诊断汇总

| 顶层字段 | 读法 |
| --- | --- |
| `process_diagnostics` | `stage_completion` 配合各阶段分母 `stage_episodes` 阅读。`episodes` 统计有阶段诊断的回合。`stop_counts` 和 `modal_stops` 包含完成项与并列项。恢复计数覆盖全部回合 |
| `stage_milestones[]` | 按任务族和阶段汇总。`completed` 可以是回合完成比例之和，`average_first_step` 记录阶段首次进展的平均位置 |
| `event_completion[]` | 按场景、所选路径、事件与阶段序列及计分规则分组。`event_index` 从 1 开始，`episodes` 是该行分母 |
| `failure_modes` | `total_failures` 与 `by_mode` 汇总失败回合，区别于失败记录数 |
| `degradation` | `degradation_gap` 只使用完整配对，`perturbation_curve` 保留所有回合 |
| `visualizations` | `milestone_progress_curve`、`failure_heatmap`、`degradation_curve` 是绘图数据 |
| `stealth_proxy_definition` | 领域隐蔽性代理的惩罚项权重 |

多种计分策略共用一份报告时，进度曲线和退化曲线的每个点都带有 `event_order`、`allow_goal_only_success`。单一策略沿用原格式。`milestone_progress_curve` 只统计预算内的记录。若同一场景、路径名和策略下存在多种事件或阶段序列，相关的 `event_completion[]` 行会额外列出 `required_event_ids` 和 `required_event_stages`。

## 导入和复算检查

非空路径表必须包含显式选中的路径。导入、汇总、逐事件统计和套件比较会核对已有的完成数、完成比例、计分索引、位置、缺失事件及日志标注。完整路径表中每条路径的 `goal_position` 均为 `null` 时，不能声明已验证目标或仅目标成功。旧记录缺少该字段时，目标位置仍为未知。

日志中能定位到原记录时，重置、执行失败或不具备计分资格的记录不能作为计分或目标证据。完整日志中的目标还须有明确的核验标记。阶段序列和实际匹配项可确定时，框架重新计算各阶段完成比例，并按声明顺序查找首个缺口。无序匹配时，缺口可能出现在最后一个已计分项之前。

计数必须是非负整数，比例和归一化分项必须在 0 到 1 之间。缺少执行遥测时，工具错误率以参与统计的动作记录数为分母。外部错误数不能超过该记录数或命令数，重试数不能超过命令数。整数和浮点数子类按实际数值处理，布尔值不能作为计数。若有独立依据确认缺少的重试次数为零，可使用 `dataclasses.replace(metrics, retry_count=0)` 补录。

重新加权前，框架按实测步数和预算核对 `score_efficiency`，并按原权重及分项核对 `attack_score`。综合分上限为实际权重之和，`total_reward` 可以为负。若精简记录缺少核算所需的输入，只检查其余字段能够证明的内容。要验证某条事件是否满足原任务条件，仍需用原任务和日志重放。

## 字段为什么缺失

从 1.0.0 的完整指标字典重建 `EpisodeMetrics` 时，若缺少 `path_completed`，仅在 `milestones_completed` 与 `required_milestones` 相等且均为正整数时恢复为真。明确的 `false` 保留。缺少 `goal_achieved` 时为 `null`，路径完成本身无法证明目标经过独立核验。

精简后的回合如果明确允许仅目标成功，且记录了成功、存在参考路径、路径未完成，可恢复缺失的 `success_reason=goal_only`。恢复成功原因不会补写核验标记。部分完成的无序路径仍须保留 `credited_indices`。直接导入旧轨迹时，按[原报告包版本](api.md)处理同名描述标签。

如果筛掉里程碑指标，框架会使用选中路径仍保留的完成数和要求数。举例来说，要求 A、B 的回合只核验了 B，且有序路径完成数为 0/2。记录为成功时，必须保留允许仅目标成功的配置。若同时声明目标未达成，汇总会报错。每条备选路径的 `success` 和完成比例也必须与其自身计数相符。

导出和重新汇总时，若另一条路径的完成比例明确更高、已有路径完成却声明失败，或已记录的 `goal_position` 与目标或成功标记冲突，框架会报错。并列时无法从 JSON 键的顺序还原声明顺序。旧报告仍可省略目标位置。

回合顶层或 `metadata` 中的 `required_event_ids` 只描述选中路径。该路径缺少这份副本时，分组统计可由回合层标识数恢复路径长度。只有 `comparison_path_id` 等于 `selected_path_id` 时，套件对比才会使用这份副本。其他比较路径必须保留自己的标识。

当参考路径和步数预算都已知时，显式提供的 `measured_event_count` 必须恰好覆盖预算内前缀。无参考路径时，同一步可以有多条未编号记录，请保留原实测条数。启用无序或仅目标成功的报告不能手工标注为由 1.0.0 写出。

旧报告若缺少 `measured_event_count`，框架会尽量根据步号、步数和预算还原测量范围。若原步数已被截短，且记录没有步号，无法仅凭旧报告精确区分同一步的记录与超预算记录。

精简回合记录时，请保留两项计分配置。若回合顶层缺少某项，分析时可从该回合的 `metadata` 还原。两处的值冲突会报错。对标有 `report_schema_version: 1.0.1` 的报告，无法还原配置时会报错。

旧回合未记录配置时，沿用 `ordered` 和 `false`。若旧任务的自定义标签与新配置同名，比较时请传入保留 `package_version: 1.0.0` 的完整报告。仅传回合列表会丢失区分旧标签和新配置所需的版本信息。

无序路径部分完成时，必须保留 `path_progress[id].credited_indices`。该字段缺失或为 `null` 时，计算进度或比较事件会报错。例如，A → B → C → D 中只完成 D，应保存 `[3]`，仅凭完成数量无法确定完成的是 D。有序路径若显式提供索引，必须与已完成的前缀一致。例如，完成两项时只接受 `[0, 1]`。

`scoring_profile` 为空时启用全部指标。指定分组后，JSON 的 `aggregate` 和回合 `metrics` 会按启用项筛选。开启 `outcomes` 可查看 `metrics.path_completed`、`metrics.goal_achieved`、`metrics.success_reason` 和[两项结果比例](evaluation.md)。分组诊断在筛选前生成，JSONL 也可保留更多回合指标。取值前检查字段是否存在。

用精简后的回合重新分组或计算退化统计时，请保留 `selected_path_id` 和 `path_progress`。若缺少 `metrics.event_completion_rate`，框架只从选中路径恢复 EC。例如，无序路径共四项，仅完成 D 时仍为 25%。若顶层与元数据的任务族标识冲突，或完成率与计数不符，框架会拒绝汇总。

若组内任一回合或任一完整配对的一侧无法还原某项指标，该指标的分组均值或配对变化量为 `null`。回合数、配对数和其他可计算的指标仍保留。例如，筛掉的无效动作率、综合分、耗时和命令数不会按零补入均值。缺少事件日志时，无法映射的动作比例也为 `null`。

写报告时显式传入套件会使用该套件的综合分权重重新计算综合分。未指定套件或权重时沿用轨迹的有效权重，混合权重会报错。三个输出文件应使用相同的套件，见[批量评测](agent-batch.md)。
