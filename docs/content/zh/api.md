# Python API

[English](../en/api.md)

以下代码从源码根目录运行，沿用[快速开始](quickstart.md)的任务和报告。读取评测安排和已有结果时不会启动交互回合。

## 加载场景集和套件

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

collection = load_scenario_set("scenarios/enterprise-network-example")
print(collection.identity)
print(collection.verify())
print(collection.names("suites"))

suite = load_suite("examples/quickstart/suite.yaml", scenario_set_root=collection)
for scenario, seed, budget in suite.iter_runs():
    print(scenario.scenario_id, seed, budget)
```

输出的最后五行从 `easy_train_00 42 50` 到 `easy_train_00 46 50`。`verify()` 校验文件清单和哈希并返回校验文件数。`names(group, include_aliases=False)` 默认只列出正式名称。`load_suite` 也接受 `easy/train` 等逻辑名称，引用整个训练套件时回合数会改变。

## 冻结任务与运行回合

`pivotbench.suite.freeze_suite_instances(suite, output_dir)` 将实例和 `manifest.yaml` 写入指定目录，返回的字典中 `instances` 列出各实例。快速开始脚本会完成这一步。更换任务时建议使用新目录。若复用目录会遗留旧实例、资源清单或回放入口，框架会在替换文件前停止。

下列类和执行器均可从 `pivotbench.eval` 导入。每次为一个实例新建环境，执行器返回 `EpisodeTrace`。

| 智能体范式 | 交互设置 | 环境类 | 回合执行器 |
| --- | --- | --- | --- |
| [规则](agentic.md) | 预定义动作 | `AgenticBenchmark` | `run_agentic_episode` |
| [强化学习（RL）](rl.md) | 预定义动作 | `RLBenchmark` | `run_rl_episode` |
| [大语言模型（LLM）](llm-actions.md) | 预定义动作 | `AgenticBenchmark` | `run_agentic_episode` |
| [大语言模型（LLM）](open-tool.md) | 命令行 | `OpenToolBenchmark` | `run_open_tool_episode` |

三个环境类都接受 `scenario_path`（字符串或 `Path`）和配置关键字。Agentic 与 RL 默认模拟，直接构造 `OpenToolBenchmark` 默认使用 Docker。模拟运行请明确传入 `execution_backend="symbolic"`。与 `dry_run`、`start_containers` 的设置冲突会引发 `ValueError`。

| 方法 | Agentic / OpenTool | RL |
| --- | --- | --- |
| `reset(seed=None)` | 返回 `Observation` | 返回 `(vector, info)` |
| `step(value)` | 传入动作字典或工具调用，返回 `StepResult` | 传入动作坐标，返回 `(vector, reward, terminated, truncated, info)` |
| `close()` | 释放环境资源 | 释放环境资源 |

使用[回合执行器](agent-loop.md)时，传入环境和策略，可用关键字 `seed` 和 `max_steps` 选择种子与预算。冻结实例只能沿用其种子，预算可以缩短。执行器负责关闭环境。

手动调用 `reset` 和 `step` 时，用 `pivotbench.eval.visibility` 的 `policy_metadata` 筛选重置上下文，用 `policy_observation` 筛选文本观测。RL 策略接收向量副本和 `policy_info(info)`。完整的 `StepResult`、原始 `info` 与配置保留在评测端。`terminated` 或 `truncated` 为真时结束回合，在 `finally` 中调用 `benchmark.close()`。详见[安全指南](safety.md)。

## 读取当步结果与最终匹配

`StepResult.info["event"]` 保存当步快照。后续切换路径或重新分配记录时，已返回的结果保持不变。有序多路径任务的逐步记录反映当时的选路。最终计分标注以 `EpisodeTrace.events` 为准。同一决策的随附记录若缺少步号或步号为 `null`，逐步计分时沿用该决策的步号。离线回放时，需为同一步的多条记录显式写入相同步号。

逐步结算时，本批次的显式步号必须等于当前步号。框架会在写入日志、更新进度和发奖前检查整批步号、记录标签、汇总键和奖励金额。步成本、成功奖励和各项里程碑奖励必须是有限数值。若检查失败，修正后可重新提交本次决策。两次决策之间补入历史日志的记录会纳入路径进度，历史里程碑不在当前步补发。

同一回合的 `max_steps` 必须是固定的正整数。要比较不同预算，应从完整日志重新回放。复用外部匹配结果组装轨迹时，实测前缀须与当前预算一致。里程碑小计和包含额外奖励分量的总金额均须为有限数值。整批试算通过后，框架才提交进度、日志和已付记录。

`Episode.append(record)` 校验并保存一条记录，返回 `None`。需要进度时读取 `episode.result`，需要完整轨迹时调用 `episode.trace()`。`Episode.observe(record)` 在写入后立即返回独立的匹配快照。记录中的嵌套只读映射会复制为普通字典。同一个字典出现在多个日志位置时，各位置独立标注。

回放先读取一次输入映射，再在同一份副本上检查来源、布尔值和 JSON 数据并计分。循环引用、非有限数值和超过解释器十进制转换上限的整数会在推进进度前报错。`PathTracker.advance` 和 `ReferenceSet.replay` 对纯标量记录也执行相同的 JSON 校验。深层记录会预先尝试复制到报告结构中，实际支持的层数取决于容器类型和解释器递归上限。

逐步结算的 `info` 可附加自定义字段。若与事件快照、奖励、终止标记或进度字段重名，以本步结算结果为准。`reward_components` 中的 `milestone` 和 `success` 由结算生成。`invalid_action` 仍参与奖励计算。

`PathTracker.record` 和 `ReferenceSet.match_records` 对同一份输入快照计分并记录步号。即使输入为惰性映射，保存的值也与计分时一致。重复引用同一子树的记录按完全展开后的最长嵌套路径检查。`type` 和 `failure_reason` 须为 JSON 标量，元组经 JSON 往返会变成数组，不能用作这两个标签。其他载荷仍可使用元组。

复用逐步计分状态时，请固定计分规则和步数预算，只在日志末尾追加记录。需要更改历史或规则时，使用完整日志重新回放。直接标注与结算先在副本上处理新记录和无序重排，成功后再提交。提交前抛错时，修正该条记录即可在原进度上重试。该保证只涉及计分数据，不撤销外部操作。

直接标注连续未命中、尚无计分或目标记录的普通日志时，框架逐次核对末行，并在首次计分、首次核验到目标、到达预算或结算前核对完整前缀。因此，较早的历史改动可能到这些时点才会报错。对于只需最终结果的长日志，使用 `Episode.append` 逐条写入，结束后调用 `episode.trace()`。

`pivotbench.core.paths.PathTracker.advance(record)` 返回本条记录推进的各条路径的 ID 及该记录当时匹配的要求索引。无序模式下，索引后续可能改变。例如，第一条路径依次要求 `{type: X}` 和 `{type: X, value: 1}`，两条成功的 X 记录的值依次为 1 和 2。两次调用对这条路径都返回索引 0，第一条记录随后改配给索引 1。用 `tracker.result().indices_for_path(0)` 可按日志顺序读到最终索引 `(1, 0)`。

建议直接使用 `tracker.result()`。手动构造 `MatchResult` 时，框架会校验以下字段。

- `positions` 按严格递增顺序列出每条路径的计分记录位置。若提供 `goal_positions`，每条路径填写一个位置或 `None`。位置从 0 开始，若提供 `measured_count`，所有位置都必须小于该值。
- `requirement_indices` 为每个计分位置提供一个要求索引，索引不能越界，同一路径内不能重复。无序匹配即使完成整条路径也须提供索引。有序匹配可省略索引，或填写从 0 开始连续递增的前缀。
- `selected` 为完成比例最高的路径索引。多条路径并列最高时，选择其中最先声明的一条。

写入轨迹标注前，框架会对照原始日志核实已声明的配对和目标位置。结构正确的匹配结果也可能来自其他回合。处理外部结果时，建议用原始任务、计分规则和完整日志调用 `replay`，重新计算预算内的全部匹配。

跨版本交换任务请使用 `TaskSpec.to_dict()` 导出的 JSON 或 YAML，交换结果请使用 JSON 报告。Python pickle 仅适合同版本对象，旧版指标快照缺少目标核验信息，需读取原报告或重新回放。

导入含旧标签的轨迹时，使用原报告的 `package_version` 指明来源。`report_schema_version` 在采用默认规则时仍可能是 `1.0.0`，不能据此判断写出报告的包版本。以下示例适用于保留完整 `metrics` 的回合。

```python
from pivotbench.benchmark import EpisodeTrace
from pivotbench.report import load_report

report = load_report("report.json")
trace = EpisodeTrace.from_report_row(report["episodes"][0], source_version=report["package_version"])
```

`source_version` 只在构造时生效。未指定来源时保留显式配置，即使省略目标核验字段也不会自动变成有序匹配。旧版指标属性对象也可以直接作为 `metrics` 传入，缺少的结果按[报告字段说明](report-fields.md)恢复。

导入器兼容 1.0.1 草稿和 1.1.0.dev0 开发快照写出的报告。即使格式版本不同，也请传入原包版本。

`from_report_row` 会核对同名字段。筛掉 `outcomes` 时，回合顶层或元数据中保留的结果仍可使用。没有目标核验记录时保持未知。若运行次数、评分分项等测量值已经丢失，导入会报错。此时可直接用 `pivotbench.report.groups.build_grouped_metrics(report["episodes"])` 汇总可用数据。手工构造 `EpisodeMetrics` 时的默认值只适合新建对象，导入报告时请传入原始回合字典。

## 独立任务的离线计分选项

以下接口接受关键字参数 `event_order` 和 `allow_goal_only_success`。省略或传 `None` 时继承该项，显式传 `"ordered"` 或 `False` 可恢复对应默认值。详见[配置优先级](protocol.md)。

| 使用时机 | 接口 |
| --- | --- |
| 加载或复用套件 | `load_suite`、`load_suite_file`、`suite.with_scoring_policy` |
| 单任务计分 | `replay`、`Episode`、`task.with_scoring_policy` |
| 套件回放 | `evaluate_suite`、`evaluate_stream` |
| 生成清单或冻结任务 | `generate_instance_manifest`、`freeze_suite_instances` |

**单任务计分**　`Episode(task, max_steps=4, event_order="unordered", allow_goal_only_success=True)` 与 `replay()` 接受相同的计分参数。单独复现旧实验时，可将已绑定计分规则的 `TaskSpec` 直接传给 `replay()`，省略覆盖参数即可沿用原规则。

**新套件实验**　用 `trial = suite.with_scoring_policy(event_order="unordered")` 创建一份无序回放配置，保留原回放套件。把 `trial` 传给评测和冻结接口，两者就会使用相同设置。`trial.validation` 只列出显式覆盖项，`trial.scoring_policy` 补齐框架默认值，给出普通任务的完整计分规则。报告按回合记录两项的生效值。

自定义 `task_loader` 返回的普通任务或带版本的未冻结任务，即使已绑定计分选项，也按新套件实验的规则计分。若实验省略某项，且对应默认值与原任务的绑定值不同，框架会发出警告。冻结快照沿用原规则。

在原始套件上可使用自定义加载器生成任务并冻结。回放已有快照时，用 `load_suite` 加载冻结目录的 `suite.yaml`，省略 `task_loader`。加载器即使与冻结时相同也会被拒绝。框架按清单核对套件标识、任务、种子、实例文件路径及两项计分规则。

回放、绑定新策略或冻结任务时，框架复制已初始化的 `TaskSpec` 状态，保留派生字段，避免再次执行子类初始化逻辑。即使子类的 `__deepcopy__` 返回自身，单次覆盖也不会改变后续默认回放。读取 1.0.0 保存的冻结槽位数据类时，如果子类字段布局未变，框架会补入 `scoring_frozen=False`。跨版本交换任务建议使用 YAML。

字符串枚举按 JSON 中实际保存的文本参与计分、分组与配对。若 `Label.MAIN` 的值为 `"main"`，以它命名的路径首项默认编号为 `main:0`。旧报告若已写出互相矛盾的编号，请从原始任务和日志重放。

## 报告与比较

- `pivotbench.benchmark.replay(task, records, max_steps=4, event_order="unordered")` 可对同一份任务和记录切换计分规则，原任务保持不变。直接调用 `pivotbench.score.metrics.compute_episode_metrics` 时，可将 `event_order` 和 `allow_goal_only_success` 与 `required_events` 或 `reference_paths` 一起传入。若传入 `match`，则沿用其计分配置，需省略上述两个选项。
- `pivotbench.benchmark.evaluate_suite(suite, evidence)` 按回合读取 `evidence(scenario_id, seed)` 返回的已验证记录。`pivotbench.benchmark.evaluate_stream(suite, messages)` 接收可交错的消息字典。两者均使用独立回放套件，按套件顺序返回轨迹，格式见[离线回放](replay.md)。
- `pivotbench.report.files.write_suite_reports(directory, traces, suite, input_files=tasks)` 将回合轨迹写入输出目录。传入目录 `Path`、轨迹列表、对应套件和输入文件路径列表。完整调用见[批量评测](agent-batch.md)。
- `pivotbench.diagnostics.comparison.compare_suites(canonical, variant, strict=True)` 接收两份解码后的报告或两组回合字典。返回 `n_pairs`、`pairs` 和 `delta_common_completion` 等字段。配对规则和示例见[任务变体分析](task-variants.md)。

- `pivotbench.report.load_report(path)` 读取 Markdown 路径对应的 JSON 报告，也可直接传入 JSON 路径。
- `pivotbench.report.load_agent_reports(paths)` 接收名称到报告路径的映射，拒绝同一个文件的重复引用。
- `pivotbench.report.align_agent_reports(reports)` 接收从策略名称到交互评测报告的字典，按照首份报告的回合顺序返回各策略的记录。遇到重复、缺失或不一致的评测条件会报错。用法见[跨范式与跨设置比较](compare-agents.md)。
