# 报告字段参考

[English](../en/report-fields.md)

以下路径以 `report_schema_version = "1.0.0"` 的 `benchmark_report.json` 为准。`[]` 表示数组中的一条记录。第一次阅读可先跟随 [`easy_train_00` 报告示例](reports.md)。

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

## 一个回合

以下字段相对于 `episodes[i]`。例如 `episodes[i].metrics.event_completion_rate` 是一个回合的 EC。

自定义标签保存在 `metadata` 中。框架会把标准分组和比较字段也写到回合顶层。阶段完成率、停止位置和失败摘要由框架计算，不能在任务元数据中预填。交互评测的配置摘要和种子来自实际加载的配置。

| 字段 | 读法 |
| --- | --- |
| `scenario_id`、`instance_id`、`seed` | 对齐回合，某些记录没有实例标识 |
| `family_id`、`instance_kind` | 任务族和实例类别，供分组与退化分析使用 |
| `metadata.evaluation_protocol`、`metadata.evaluation_config_digest` | 交互任务的协议和加载后配置的摘要。缩短运行预算时还要单独核对 `max_steps`。独立回放不生成交互配置摘要 |
| `metadata.configuration_frozen`、`metadata.scenario_seed` | 是否加载了冻结实例，以及配置使用的种子。未冻结的配置需另行核对外部资源版本。重置种子见 `seed` |
| `interface`、`execution_backend`、`public_action_catalog` | 交互接口、执行后端及策略重置时是否收到目录 |
| `steps`、`max_steps` | 预算内已用步数和本回合的有效步数上限 |
| `scenario_max_steps` | 场景原始上限，冻结实例取冻结时的值。场景未声明时取套件或加载配置的上限。独立回放使用回放预算 |
| `total_reward`、`success` | 累计奖励和任务结果 |
| `metrics`、`tool_stats` | 回合指标中的 `wall_clock_seconds` 统计决策循环。OpenTool 的 `tool_stats.wall_clock_seconds` 只累计工具运行时处理调用的耗时 |
| `selected_path_id`、`comparison_path_id` | 最终计分路径和预先指定的对照路径 |
| `path_progress[id]` | `completed`、`required`、`required_event_ids`、`credited_positions` 和路径 EC |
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
| `matched_required_event_index`、`next_required_event_index` | 从 0 开始的匹配位置与下一个位置。全部完成时下一个位置等于路径长度。判断计分应查看 `credited`，不能仅凭索引推断 |
| `path_credits` | 各路径在这条记录上匹配到的位置 |

## 诊断汇总

| 顶层字段 | 读法 |
| --- | --- |
| `process_diagnostics` | `stage_completion` 配合各阶段分母 `stage_episodes` 阅读。`episodes` 统计有阶段诊断的回合。`stop_counts` 和 `modal_stops` 包含完成项与并列项。恢复计数覆盖全部回合 |
| `stage_milestones[]` | 按任务族和阶段汇总。`completed` 可以是回合完成比例之和，`average_first_step` 记录阶段首次进展的平均位置 |
| `event_completion[]` | 按场景、所选路径及事件与阶段序列分组。`event_index` 从 1 开始，`episodes` 是该行分母 |
| `failure_modes` | `total_failures` 与 `by_mode` 汇总失败回合，区别于失败记录数 |
| `degradation` | `degradation_gap` 只使用完整配对，`perturbation_curve` 保留所有回合 |
| `visualizations` | `milestone_progress_curve`、`failure_heatmap`、`degradation_curve` 是绘图数据 |
| `stealth_proxy_definition` | 领域隐蔽性代理的惩罚项权重 |

## 字段为什么缺失

`scoring_profile` 为空时启用全部指标。指定分组后，JSON 的 `aggregate` 和回合 `metrics` 会按启用项筛选。例如快速开始未启用 `token_cost`。分组诊断在筛选前生成，JSONL 也可保留更多回合指标。取值前检查字段是否存在。

写报告时显式传入套件会使用该套件的综合分权重重新计算综合分。未指定套件或权重时沿用轨迹的有效权重，混合权重会报错。三个输出文件应使用相同的套件，见[批量评测](agent-batch.md)。
