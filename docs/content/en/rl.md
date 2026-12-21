# Reinforcement learning agents

[简体中文](../zh/rl.md)

Check whether your model predicts coordinates or a catalog index. The raw RL environment expects coordinates. Prepare `agent_run.py` and the frozen `easy_train_00` instances in [the interaction loop](agent-loop.md).

Use a non-negative integer for the RL evaluation seed. Zero is valid. For a frozen instance, the reset seed must match the instance seed.

## Understand one prediction

For seed 42, `benchmark.env.observation_space` contains 201 `float32` values in the range 0 to 1. The first two describe elapsed and remaining step fractions. Seven groups of role-slot states follow, then a credential flag, the previous action type and its status. Inspect `benchmark.env.encoder.describe()` for the layout. Slot count differs from the number of visible hosts.

The raw `action_space` is `MultiDiscrete([11, 26, 26, 13])`. The four integers encode action type, source slot, target slot and variant. Even in-range combinations can lack a mapping in the current scenario. Invalid actions cost a step. Booleans and floats are invalid coordinates.

## Check vectors and coordinates

Save `my_rl.py` at the source root. Use the fixed wait coordinates to check the call signature.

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

Both predictions should print `(201,) float32 (10, 0, 0, 0)`. This encodes the same decision as ID `30` in the [rule example](agentic.md). Event completion remains zero after two steps.

`run_rl_episode` checks these forms in order: a callable `policy(vector, info)`, `policy.act(vector, info)` and `policy.predict(vector)`. The first two return coordinates directly. For a tuple returned by `predict`, the runner takes the first item as the action. Use the first two signatures for a bare tuple of four integers. The runner copies the vector, filters `info` and withholds the text interfaces' reset catalog.

## Use a trained model

If your model predicts coordinates, call it inside the function above and return the action portion. To train your own algorithm, use the Gymnasium environment at `RLBenchmark.env`. Keep observation and action encodings consistent across training and evaluation. Record training and evaluation seeds separately.

The [quick start PPO](quickstart.md) uses `SemanticActionEnv` to deduplicate representable coordinates in catalog order, yielding `Discrete(31)`. The model predicts an index. `SemanticModelPolicy` translates it back to coordinates. Ordering can change between tasks.

With a trusted `model.zip` and `training_manifest.json`, install `.[rl]` and **replace all of** `my_rl.py` with the following. It checks catalog order and vector size across all five instances at load time.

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

Rerun `python agent_run.py my_rl`. Resolve any space or mapping errors before [batch evaluation](agent-batch.md). This example uses deterministic predictions. After checking integration on the training scenario, select a [test suite](collections/selection.md) to measure generalization.
