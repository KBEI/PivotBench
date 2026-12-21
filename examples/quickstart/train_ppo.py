"""Train PPO on the symbolic backend with a discrete action catalog. Save the model and its
training manifest for evaluation with eval_ppo.py.

在模拟后端用离散动作目录训练 PPO，保存模型和训练清单。可用 eval_ppo.py 评测保存的模型。
"""

from __future__ import annotations

import argparse
import time
from contextlib import closing
from pathlib import Path

if __package__:
    from ._lib.ppo import check_output, load_ppo, save_checkpoint, training_identity
    from ._lib.suite import quickstart_suite
else:
    from _lib.ppo import check_output, load_ppo, save_checkpoint, training_identity
    from _lib.suite import quickstart_suite

from pivotbench.eval.interfaces import make_gym_env


def build_parser() -> argparse.ArgumentParser:
    """Define command-line options for training and saving the model.

    定义训练参数和模型保存选项。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/quickstart/ppo"))
    parser.add_argument("--timesteps", type=int, default=200_000, help="Total PPO environment steps.")
    parser.add_argument("--seed", type=int, default=0, help="PPO random seed.")
    parser.add_argument("--device", default="cpu", help="Torch device for training (default: cpu).")
    parser.add_argument("--n-steps", type=int, default=2048, help="PPO rollout length per environment.")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--gamma", type=float, default=0.99)
    parser.add_argument("--ent-coef", type=float, default=0.0)
    parser.add_argument("--verbose", type=int, choices=(0, 1, 2), default=0, help="SB3 verbosity.")
    return parser


def train(args: argparse.Namespace) -> tuple[Path, Path]:
    """Train PPO and return the checkpoint and manifest paths.

    训练 PPO 模型，返回检查点和训练清单的路径。
    """
    if args.timesteps <= 0 or args.n_steps < 2 or args.batch_size < 2:
        raise SystemExit("timesteps must be positive and n-steps and batch-size must each be at least 2.")
    try:
        check_output(args.output_dir)
    except OSError as exc:
        raise SystemExit(f"{exc}. Choose a new directory with --output-dir.") from exc
    PPO = load_ppo()
    if __package__:
        from ._lib.training_env import SemanticActionEnv
    else:
        from _lib.training_env import SemanticActionEnv

    suite = quickstart_suite()
    scenario = suite.scenarios[0]
    max_steps = scenario.max_steps if scenario.max_steps is not None else suite.max_steps
    identity = training_identity(suite)
    with closing(make_gym_env(scenario.path, execution_backend="symbolic", max_steps=max_steps)) as raw_env:
        try:
            return _train(args, PPO, SemanticActionEnv(raw_env), identity)
        except FileExistsError as exc:
            raise SystemExit(f"{exc}. Choose a new directory with --output-dir.") from exc


def _train(args, PPO, env, identity) -> tuple[Path, Path]:
    model = PPO(
        "MlpPolicy",
        env,
        seed=args.seed,
        device=args.device,
        verbose=args.verbose,
        n_steps=args.n_steps,
        batch_size=args.batch_size,
        learning_rate=args.learning_rate,
        gamma=args.gamma,
        ent_coef=args.ent_coef,
    )
    started = time.monotonic()
    model.learn(total_timesteps=args.timesteps, progress_bar=False)
    elapsed = time.monotonic() - started

    metadata = {
        **identity,
        "requested_timesteps": args.timesteps,
        "elapsed_seconds": round(elapsed, 3),
        "hyperparameters": {
            "n_steps": args.n_steps,
            "batch_size": args.batch_size,
            "learning_rate": args.learning_rate,
            "gamma": args.gamma,
            "ent_coef": args.ent_coef,
        },
        "observation_size": int(env.observation_space.shape[0]),
        "raw_action_nvec": env.unwrapped.action_space.nvec.tolist(),
        "action_space": "Discrete(quickstart_public_action_catalog)",
        "action_catalog": env.catalog,
    }
    checkpoint, manifest_path = save_checkpoint(args.output_dir, model, metadata)
    print(f"PPO training: {model.num_timesteps} timesteps ({args.timesteps} requested) in {elapsed:.1f}s on {args.device}")
    print(f"checkpoint: {checkpoint}")
    print(f"manifest: {manifest_path}")
    print(f'Next: python examples/quickstart/eval_ppo.py --model "{checkpoint.as_posix()}"')
    return checkpoint, manifest_path


def main() -> None:
    """Parse arguments and start PPO training.

    解析参数并启动 PPO 训练。
    """
    args = build_parser().parse_args()
    train(args)


if __name__ == "__main__":
    main()
