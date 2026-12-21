# 强化学习智能体

[English](../en/rl.md)

先确认模型预测的是一组坐标，还是动作表中的一个索引。两者都可以接入 RL，但只有前者能直接交给原始环境。按[交互流程](agent-loop.md)准备 `agent_run.py` 与 `easy_train_00` 的冻结实例。

RL 的评测种子须为非负整数，允许使用 `0`。使用冻结实例时，重置种子须与实例一致。

## 理解一次预测

在种子 42 上，`benchmark.env.observation_space` 是长度 201 的 `float32` 向量空间，取值范围为 0 到 1。前两项是已用和剩余步数的比例，随后是七组按角色槽位排列的状态、凭据标记、上一步动作类型和执行状态。`benchmark.env.encoder.describe()` 列出布局。槽位数量与当前可见主机数不同。

原始 `action_space` 为 `MultiDiscrete([11, 26, 26, 13])`。四个整数依次表示动作类型、来源槽位、目标槽位和变体。范围内的组合也可能在当前场景无法映射。无效动作消耗一步，不能用布尔值或小数代替整数。

## 验证向量与坐标

在源码根目录保存 `my_rl.py`。先用固定的等待坐标检查调用约定。

```python
from pivotbench.envs.enterprise.structured_actions import StructuredAction

interface = "rl"


def make_policy():
    wait = StructuredAction("wait", "none", "none", "default").as_tuple()

    def predict(vector, info):
        print(vector.shape, vector.dtype, wait)
        return wait

    return predict
```

```bash
python agent_run.py my_rl
```

前两次预测都应显示 `(201,) float32 (10, 0, 0, 0)`。这与[规则示例](agentic.md)的动作编号 `30` 表达同一决策。两步后事件完成率为零。

接入已有模型时，`run_rl_episode` 依次尝试可调用对象 `policy(vector, info)`、`policy.act(vector, info)` 和 `policy.predict(vector)`。前两种直接返回坐标。第三种若返回元组，执行器取第一项作为动作，因此裸四元组适合前两种写法。执行器复制向量并筛选 `info`，不会给 RL 策略发送文本接口的重置目录。

## 使用训练好的模型

若模型直接预测四维坐标，可以在上面的函数中调用模型，并返回动作部分。训练自己的算法时，`RLBenchmark` 的 `.env` 提供 Gymnasium 环境。训练和评测必须使用一致的编码与动作表示，分别记录训练种子和评测种子。

[快速开始的 PPO](quickstart.md) 使用 `SemanticActionEnv`，将可表示的动作坐标按目录顺序去重，构建 `Discrete(31)`。模型预测一个索引，`SemanticModelPolicy` 再将其映射回坐标。索引顺序可能随任务改变。

已有可信的 `model.zip` 和 `training_manifest.json` 时，安装 `.[rl]`，将 `my_rl.py` **整体替换**为以下内容。它在加载时检查五个实例的目录顺序和向量长度。

```python
from contextlib import closing
from pathlib import Path

from stable_baselines3 import PPO
from agent_run import FROZEN, entries
from pivotbench.eval import RLBenchmark
from examples.quickstart._lib.ppo import SemanticModelPolicy, check_model, read_training_manifest
from examples.quickstart._lib.suite import quickstart_suite

interface = "rl"
checkpoint = Path("runs/quickstart/ppo/model.zip")
manifest = read_training_manifest(checkpoint, quickstart_suite())
model = PPO.load(checkpoint, device="cpu")
coords = [a["coordinates"] for a in manifest["action_catalog"]]
for entry in entries():
    task = FROZEN / entry["path"]
    with closing(RLBenchmark(task, execution_backend="symbolic")) as b:
        check_model(model, manifest, b.env)


def make_policy():
    return SemanticModelPolicy(model, coords, deterministic=True)
```

再次运行 `python agent_run.py my_rl`，确认没有空间或映射错误，再做[批量评测](agent-batch.md)。这里使用确定性预测。在训练场景上验证接入后，另选[测试套件](collections/selection.md)衡量泛化能力。
