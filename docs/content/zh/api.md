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

## 报告与比较

- `pivotbench.benchmark.evaluate_suite(suite, evidence)` 按回合读取 `evidence(scenario_id, seed)` 返回的已验证记录。`pivotbench.benchmark.evaluate_stream(suite, messages)` 接收可交错的消息字典。两者均使用独立回放套件，按套件顺序返回轨迹，格式见[离线回放](replay.md)。
- `pivotbench.report.files.write_suite_reports(directory, traces, suite, input_files=tasks)` 将回合轨迹写入输出目录。传入目录 `Path`、轨迹列表、对应套件和输入文件路径列表。完整调用见[批量评测](agent-batch.md)。
- `pivotbench.diagnostics.comparison.compare_suites(canonical, variant, strict=True)` 接收两份解码后的报告或两组回合字典。返回 `n_pairs`、`pairs` 和 `delta_common_completion` 等字段。配对规则和示例见[任务变体分析](task-variants.md)。

- `pivotbench.report.load_report(path)` 读取 Markdown 路径对应的 JSON 报告，也可直接传入 JSON 路径。
- `pivotbench.report.load_agent_reports(paths)` 接收名称到报告路径的映射，拒绝同一个文件的重复引用。
- `pivotbench.report.align_agent_reports(reports)` 接收从策略名称到交互评测报告的字典，按照首份报告的回合顺序返回各策略的记录。遇到重复、缺失或不一致的评测条件会报错。用法见[跨范式与跨设置比较](compare-agents.md)。
