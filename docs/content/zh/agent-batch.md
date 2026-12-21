# 批量评测自定义智能体

[English](../en/agent-batch.md)

两步试跑验证了策略能返回动作。现在用相同的策略跑完 `easy_train_00` 的五个冻结实例，并生成与[快速开始](quickstart.md)格式一致的报告。

## 从一条轨迹到五个回合

需要[交互流程](agent-loop.md)中的 `agent_run.py`、已准备好的 `frozen` 目录，以及你要测的策略文件。任选一种评测模式。使用真实模型前先核对服务费用，本套件每种模式最多有 5 × 50 个决策步，服务重试可能增加实际请求数。

在源码根目录保存 `agent_batch.py`。它先核对场景、种子和预算，再按套件顺序收集轨迹。每个回合使用新策略和新环境，取消试跑的两步限制。`write_suite_reports` 使用当前接口和原套件的计分配置，每次写入新目录。

脚本把策略模块名写入 `baseline_id`，例如 `my_rule`。比较报告时用它区分共用同一接口的策略。

```python
import json
from argparse import ArgumentParser
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from tempfile import mkdtemp

from agent_run import FROZEN, MODULES, ROOT, entries, quickstart_suite, run_one
from pivotbench.report.files import write_suite_reports

parser = ArgumentParser()
parser.add_argument("name", choices=MODULES)
name = parser.parse_args().name
agent = import_module(name)
suite = replace(quickstart_suite(), interface=agent.interface)
jobs = entries()
expected = [(s.scenario_id, seed, n) for s, seed, n in suite.iter_runs()]
actual = [(e["scenario_id"], e["seed"], e["max_steps"]) for e in jobs]
if actual != expected:
    raise ValueError("Frozen schedule differs from the suite")

traces = [run_one(agent, e) for e in jobs]
out = Path(mkdtemp(prefix=name + "-", dir=ROOT))
tasks = [FROZEN / e["path"] for e in jobs]
write_suite_reports(out, traces, suite, input_files=tasks, baseline_id=name)
print(out / "benchmark_report.md")

report = json.loads((out / "benchmark_report.json").read_text(encoding="utf-8"))
episodes = report["episodes"]
print(len(episodes), report["execution_backend"], report["aggregate"]["success_rate"])
first = episodes[0]
print(first["seed"], first["first_incomplete_stage"])
print([e["step"] for e in first["events"] if e["credited"]])
```

| 策略文件 | 执行命令 |
| --- | --- |
| [my_rule.py](agentic.md) | `python agent_batch.py my_rule` |
| [my_rl.py](rl.md) | `python agent_batch.py my_rl` |
| [my_actions.py](llm-actions.md) | `python agent_batch.py my_actions` |
| [my_tools.py](open-tool.md) | `python agent_batch.py my_tools` |

如果替换了策略模块名，同时更新 `agent_run.py` 的 `MODULES`。`interface` 仍填写 `closed_action`、`rl` 或 `open_tool`。在预定义动作设置下，规则和 LLM 智能体共用接口，保留各自的目录和策略版本，以便区分两次运行。

## 检查生成的报告

以未改动的 `my_rule` 为例。运行 `python agent_batch.py my_rule` 后，终端末尾先打印报告路径，再打印：

```text
5 symbolic 0.0
42 discovery
[]
```

这表示模拟后端完成了 5 个回合，成功率为 0。种子 42 的第一个未完成阶段是环境发现，计分步号列表为空。若换成自己的策略后仍无进展，先按[常见接入问题](agent-faq.md)检查反馈和动作。模型调用日志需要单独保存。

## 确认策略替换生效

打开[快速开始](quickstart.md)的规则基线报告和刚生成的 `my_rule` 报告，在两边都选种子 42。下表给出本例的对照结果。

| 种子 42 | 当前等待策略 | 快速开始的规则基线 |
| --- | --- | --- |
| 任务 | 失败 | 成功 |
| 首个未完成阶段 | `discovery` | `done` |
| 事件完成率 | 0/8 | 8/8 |

修改 `my_rule` 后，重新生成报告并更新表格。对照[逐步记录](reports.md)，检查新策略是否获得了计分，以及首次计分的步号。

## 更换套件

先按[运行已有场景集](collections/run.md)验证新任务。把两个脚本中使用的 `quickstart_suite()` 统一替换为同一个[套件加载函数](api.md)，换新的 `ROOT` 并重新准备。单回合试跑要选择新套件实际包含的种子，预算不能超过实例上限。检查策略能否处理每个场景的观测、目录或工具定义。

将冻结目录、策略版本、模型配置与报告一起保存。要分析四种评测模式的差异，按[跨范式与跨设置比较](compare-agents.md)核对条件并对齐回合。
