# 智能体交互流程

[English](../en/agent-loop.md)

一次接入可以先只回答一个问题：智能体能否读到第 0 步的观测，返回一次决策，再读到第 1 步的反馈？下面用 `easy_train_00` 的种子 42 做这个检查。

## 谁调用谁

以 Agentic 和 OpenTool 为例，每个回合由框架的执行器驱动。

| 时机 | 执行器调用 | 返回值或作用 |
| --- | --- | --- |
| 启动环境 | `benchmark.reset(seed)` | 得到初始观测 |
| 初始化策略 | `policy.reset(metadata)` | 保存本回合公开目录或工具定义，清空上回合状态 |
| 请求决策 | `policy.act(observation)` | 返回包含一个动作或工具调用的 Python `dict`，内容须可编码为 JSON |
| 环境执行 | `benchmark.step(call)` | 产生下一次观测、奖励和结束标志 |
| 结束回合 | `policy.close()`、`benchmark.close()` | 释放资源，执行器返回 `EpisodeTrace` |

**两次 reset 的接收者不同。** 策略从 `metadata` 读取 `scenario_id`、`seed`、`interface`、`max_steps` 和接口专属字段。环境返回的初始观测中没有动作目录。后续策略读取 `raw_text`、`step`、`done` 和已筛选的 `info`。RL 的调用约定另见[向量策略](rl.md)。

执行器在任务终止、截断或达到预算时停止。策略能使用公开反馈，评测端保留完整事件、评分和参考路径。自己管理循环时请遵守 [Python API 的信息边界](api.md)。

## 准备共用脚本

按[安装](install.md)准备包含 `gym` 依赖的环境。在源码根目录新建 `agent_run.py`，后面四种评测模式各自只需要再保存一个策略文件。`make_policy()` 是这组教程约定的策略工厂，每个回合创建一次。模块名写在 `MODULES` 中，只加载自己信任的文件。

```python
from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path

import yaml
from examples.quickstart._lib.suite import quickstart_suite
from pivotbench.eval import (
    AgenticBenchmark, RLBenchmark, OpenToolBenchmark,
    run_agentic_episode, run_rl_episode, run_open_tool_episode,
)
from pivotbench.suite import freeze_suite_instances

ROOT = Path("runs/integration")
FROZEN = ROOT / "frozen"
RUNNERS = {
    "closed_action": (AgenticBenchmark, run_agentic_episode),
    "rl": (RLBenchmark, run_rl_episode),
    "open_tool": (OpenToolBenchmark, run_open_tool_episode),
}
MODULES = ("my_rule", "my_rl", "my_actions", "my_tools")


def entries():
    manifest = (FROZEN / "manifest.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(manifest)["instances"]


def run_one(agent, entry, limit=None):
    cls, run = RUNNERS[agent.interface]
    task = FROZEN / entry["path"]
    env = cls(task, execution_backend="symbolic")
    try:
        policy = agent.make_policy()
    except BaseException:
        env.close()
        raise
    steps = entry["max_steps"] if limit is None else limit
    trace = run(env, policy, seed=entry["seed"], max_steps=steps)
    for key in ("evaluation_protocol", "evaluation_config_digest"):
        if trace.metadata[key] != entry[key]:
            raise ValueError(f"Check frozen instance: {key}")
    return trace


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("name", choices=("prepare", *MODULES))
    name = parser.parse_args().name
    if name == "prepare":
        FROZEN.mkdir(parents=True, exist_ok=False)
        freeze_suite_instances(quickstart_suite(), FROZEN)
        print([(e["seed"], e["max_steps"]) for e in entries()])
    else:
        sample = next(e for e in entries() if e["seed"] == 42)
        trace = run_one(import_module(name), sample, limit=2)
        print(trace.scenario_id, trace.seed, trace.steps, trace.success)
        print(trace.metrics.event_completion_rate)
```

## 冻结五个实例

在源码根目录运行一次：

```bash
python agent_run.py prepare
```

```text
[(42, 50), (43, 50), (44, 50), (45, 50), (46, 50)]
```

每对数字分别表示种子和步数上限。`runs/integration/frozen/manifest.yaml` 记录这五个实例。四篇教程共用这个目录，已有目录会受到保护。更新任务时换一个新的 `ROOT`，再重新准备。

清单中每个实例的 `max_steps` 是冻结时确定的步数上限，`complexity_parameters.budget_limit` 按该上限生成。冻结 YAML 里 `benchmark.family.difficulty_parameters` 保留模板或扰动参数，用于校验配置摘要。单次运行可进一步缩短预算，实际值见回合报告的 `max_steps`。

## 运行自己的策略

从[规则 · 预定义动作](agentic.md)、[RL · 预定义动作](rl.md)、[LLM · 预定义动作](llm-actions.md)或 [LLM · 命令行](open-tool.md)中任选一篇，保存对应文件，再运行该页的命令。脚本显式使用 `symbolic`，只缩短本次执行预算。最后两行依次显示场景、种子、实际步数、任务成功标记和事件完成率。

试跑只返回一条轨迹。[批量评测](agent-batch.md)会复用同一个 `run_one`，按原预算运行并写出标准报告。
