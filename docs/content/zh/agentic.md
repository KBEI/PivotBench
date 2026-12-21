# 规则智能体

[English](../en/agentic.md)

如果你的策略能根据当前观测选出一项预定义动作，就可以使用 Agentic。先按[交互流程](agent-loop.md)准备 `agent_run.py` 和冻结实例。本页在 `easy_train_00` 上做一次有明确预期的对照实验。

## 用公开目录选择动作

在源码根目录保存 `my_rule.py`。这个策略读取可见主机数量，从当前目录中找到等待动作，并打印每次决策时的步数。

```python
from pivotbench.eval import PythonCallbackPolicy

interface = "closed_action"


def decide(observation, metadata):
    actions = metadata["benchmark_actions"]
    index = next(i for i, a in enumerate(actions) if a["type"] == "wait")
    hosts = observation.info.get("discovered_hosts", [])
    print("step", observation.step, "visible", len(hosts), "id", index)
    return {"action_id": index}


def make_policy():
    return PythonCallbackPolicy(decide)
```

```bash
python agent_run.py my_rule
```

```text
step 0 visible 5 id 30
step 1 visible 5 id 30
easy_train_00 42 2 False
0.0
```

第 0 步已经知道五台主机。第二次调用时步数增加，说明环境处理了第一步。等待没有提供新的服务证据，因此任务未完成、事件完成率为零。

## 换成自己的决策逻辑

保留 `make_policy()`，把 `decide` 中的查找条件换成你的规则。`observation.info` 中的 `known_services` 和 `recent_events` 等字段可能缺省，先检查可用信息。用原目录的下标返回 `{"action_id": index}`。如果先筛选候选项，记得保留原下标。越界编号会消耗一步。

需要跨步保存状态时，可以直接实现 `reset(metadata)`、`act(observation)` 和 `close()`，让 `make_policy()` 返回该对象。每个回合在 `reset` 中初始化历史记录并重新读取目录。`30` 只是这份目录中的等待编号。

## 与已有策略对照

[快速开始](quickstart.md)中的 `RuleBasedAgenticPolicy` 展示了依赖观测变化的多步决策。将 `make_policy` 改为返回你自己的策略对象后，先核对第二步的反馈，再运行[完整套件](agent-batch.md)。比较时记录策略使用了哪些公开字段，包括可能暗示动作效果的目录标签。
