# 跨范式与跨设置比较

[English](../en/compare-agents.md)

在同一组 `easy_train_00` 实例上，可以固定交互设置比较不同智能体，也可以固定模型比较两种交互设置。若要比较同一策略在不同任务上的表现，见[任务变体分析](task-variants.md)。

## 准备四份报告

按[批量评测](agent-batch.md)分别运行四种评测模式，或使用[快速开始](quickstart.md)生成的完整报告。每份报告须覆盖种子 42–46，每回合上限为 50 步，并包含成功率和 EC。保存实际策略名称、训练或模型种子、检查点、提示和推理参数。

先在每份报告的 `episodes` 中核对 `interface` 和 `public_action_catalog`。前者标识[交互接口](interfaces.md)，后者说明执行器是否向策略公开了动作目录。

| 智能体范式 | 交互设置 | `interface` | 还需要核对的条件 |
| --- | --- | --- | --- |
| 规则 | 预定义动作 | `closed_action` | 规则版本和动作目录顺序 |
| RL | 预定义动作 | `rl` | 执行器不在重置时提供目录。另记 PPO 检查点和动作映射包装器 |
| LLM | 预定义动作 | `closed_action` | 与规则共用接口，需用模型和提示记录区分策略 |
| LLM | 命令行 | `open_tool` | 本例模拟后端提供目录，Docker 后端不提供。记录可用工具和调用预算 |

## 对齐实例并计算结果

保存为 `compare_agents.py`，运行 `python compare_agents.py`。按提示为每种评测模式输入一份报告的路径，Markdown 和 JSON 二选一。

多次训练时，每个训练种子单独生成一份报告。`align_agent_reports` 会核对同一份报告、回合和回合元数据中记录的 `model_seed`，这些值必须是同一个整数。不同策略可以使用不同的训练种子。未记录训练种子的回合需自行核实模型来源。

脚本用 `baseline_id` 区分规则策略和使用同一接口的 LLM 策略。每行列出的两个标识分别来自快速开始和自定义接入教程。若使用其他策略名，请先核对来源，再更新 `regimes` 中对应的标识。缺少标识时请重新生成有明确来源的报告。

```python
from statistics import mean
from pivotbench.report import align_agent_reports, load_agent_reports

regimes = {
    "规则 · 预定义动作": ("closed_action", ("rule", "my_rule")),
    "RL · 预定义动作": ("rl", ("ppo", "my_rl")),
    "LLM · 预定义动作": ("closed_action", ("llm_closed_action", "my_actions")),
    "LLM · 命令行": ("open_tool", ("llm_open_tool", "my_tools")),
}
paths = {label: input(f"{label} benchmark_report.md > ") for label in regimes}
reports = load_agent_reports(paths)
for label, report in reports.items():
    interface, methods = regimes[label]
    if report.get("baseline_id") not in methods:
        raise ValueError(f"{label}: expected baseline_id in {methods}, check the report path")
    if report.get("interface") != interface or report.get("suite_id") != "quickstart":
        raise ValueError(f"{label}: check interface and suite")

for label, rows in align_agent_reports(reports).items():
    runs = sorted((e["scenario_id"], e["seed"], e["max_steps"]) for e in rows)
    if runs != [("easy_train_00", k, 50) for k in range(42, 47)]:
        raise ValueError(f"{label}: expected five full quick start episodes")
    print(label, reports[label]["baseline_id"], paths[label], mean(e["success"] for e in rows),
          mean(e["metrics"]["event_completion_rate"] for e in rows),
          mean(e["steps"] for e in rows),
          sorted({e["public_action_catalog"] for e in rows}))
```

每行输出评测模式、方法标识、报告路径、成功率、平均 EC、平均步数和目录可见性。脚本按场景、实例和重置种子对齐，检查配置种子、冻结状态、配置摘要、协议、后端、预算和计分口径。四组都使用冻结实例，或都使用未冻结配置。请另行核对提示、模型身份与训练数据。只跑两步的试验即使摘要相同也无法通过预算检查。

沿用接入教程中的等待策略和固定回复时，四种模式的成功率和 EC 均为 0。汇总表中，未评测的模式留空，以便与实测为 0 的结果区分。

## 如何解释差异

1. **任务结果。** 给出成功数和分母。两组成功率相同时，检查是否在相同实例上成功。
2. **过程差异。** 逐个对齐失败回合，查看 `first_incomplete_stage` 和[首个计分差异](process-diagnostics.md)。检查当时能够看到的输入。
3. **效率与代价。** 在双方都成功的实例上比较步数。额外报告模型请求、工具执行次数和耗时。一次工具调用与一次预定义动作可能包含不同的工作量。

- **跨范式比较**时，固定交互设置为预定义动作，在同一组实例上比较规则、RL 和 LLM 智能体，记录观测内容与动作表示的差异。
- **跨设置比较**时，固定模型和采样参数，记录预定义动作与命令行在工具、目录可见性、动作粒度和证据验证方式上的差异。注明反馈来自模拟后端还是实际环境。

若两项同时变化，只能报告评测模式之间的差异，不能将差异全部归因于模型。同一训练场景的五个种子适合检查流程，泛化结论需要[独立测试任务](collections/selection.md)。

`compare_suites` 用于同一方法下的任务对照。若两份报告都缺少方法标签，配对前请核对两次评测使用的方法是否一致。
