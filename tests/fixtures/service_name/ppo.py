"""Tabular PPO-Clip for the three-step configuration check. NumPy only.

仅用 NumPy 实现表格型 PPO-Clip，供三步配置检查使用。
"""

from __future__ import annotations

from contextlib import closing

import numpy as np

from pivotbench.eval.interfaces import RLBenchmark


def probabilities(logits):
    weights = np.exp(logits - logits.max(axis=-1, keepdims=True))
    return weights / weights.sum(axis=-1, keepdims=True)


def actions_for(benchmark):
    templates = benchmark.core_env.scenario.benchmark_actions
    return [benchmark.env.codec.indices_from_template(t) for t in templates]


def state(obs, horizon):
    # The public Gym observation starts with elapsed budget. This tiny policy learns a distribution
    # for each decision time, without any grader state.
    # 公开的 Gym 观测以已用预算比例开头。策略按决策时刻学习动作分布，无需读取计分状态。
    return round(float(obs[0]) * horizon)


def update(logits, values, batch):
    """Optimize one on-policy batch, holding old probabilities and advantages fixed.

    用当前策略采集的一批样本更新模型，保持旧策略概率和优势估计不变。
    """
    times, choices, old, returns = map(np.asarray, zip(*batch))
    advantage = returns - values[times]
    advantage = (advantage - advantage.mean()) / (advantage.std() + 1e-8)
    one_hot = np.eye(logits.shape[1])[choices]
    for _ in range(6):
        probs = probabilities(logits[times])
        ratio = probs[np.arange(len(times)), choices] / old
        # Gradient of min(ratio * A, clip(ratio, 0.8, 1.2) * A).
        # 计算 min(ratio * A, clip(ratio, 0.8, 1.2) * A) 的梯度。
        clipped = ((advantage > 0) & (ratio > 1.2)) | ((advantage < 0) & (ratio < 0.8))
        weight = np.where(clipped, 0.0, ratio * advantage)
        gradient = weight[:, None] * (one_hot - probs)
        np.add.at(logits, times, 1.5 * gradient / len(batch))
        np.add.at(values, times, (returns - values[times]) / len(batch))


def train(task, horizon, path, seed=11, batches=12):
    rng = np.random.default_rng(seed)
    with closing(RLBenchmark(task, execution_backend="symbolic")) as env:
        actions = actions_for(env)
        logits = np.zeros((horizon, len(actions)))
        values = np.zeros(horizon)
        for _ in range(batches):
            batch = []
            for _ in range(32):
                obs, _ = env.reset(seed=int(rng.integers(2**31)))
                trajectory = []
                for _ in range(horizon):
                    t = state(obs, horizon)
                    probs = probabilities(logits[t])
                    choice = rng.choice(len(actions), p=probs)
                    obs, reward, done, truncated, _ = env.step(actions[choice])
                    trajectory.append((t, choice, probs[choice], reward))
                    if done or truncated:
                        break
                total = 0.0
                for t, choice, old, reward in reversed(trajectory):
                    total = reward + 0.99 * total
                    batch.append((t, choice, old, total))
            update(logits, values, batch)
    np.savez(path, logits=logits, actions=actions)


def load_policy(env, horizon, path):
    actions = actions_for(env)
    with np.load(path, allow_pickle=False) as saved:
        logits = saved["logits"]
        if (logits.shape != (horizon, len(actions)) or not np.isfinite(logits).all()
                or not np.array_equal(saved["actions"], actions)):
            raise ValueError("Incompatible checkpoint for service-name fixture.")
    return lambda obs, info: actions[int(logits[state(obs, horizon)].argmax())]
