"""Evaluate a checkpoint from train_ppo.py and write standard reports. Predicted indices map back
to scenario actions. Predictions are deterministic by default.

加载 train_ppo.py 保存的模型，将预测的动作索引映射到场景动作并生成标准报告。默认采用确定性预测。
"""

from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import mkdtemp

from pivotbench.eval.interfaces import RLBenchmark
from pivotbench.eval.runners import run_rl_episode
from pivotbench.report.files import write_suite_reports
from pivotbench.suite import freeze_suite_instances

if __package__:
    from ._lib.ppo import SemanticModelPolicy, check_model, load_ppo, read_training_manifest
    from ._lib.suite import quickstart_suite
else:
    from _lib.ppo import SemanticModelPolicy, check_model, load_ppo, read_training_manifest
    from _lib.suite import quickstart_suite


def _manifest_path(model_path: Path) -> Path:
    if model_path.is_dir():
        model_path = model_path / "model.zip"
    return model_path.with_name("training_manifest.json")


def build_parser() -> argparse.ArgumentParser:
    """Define command-line options for the checkpoint and evaluation.

    定义检查点路径和评测选项。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Path to model.zip produced by train_ppo.py.")
    parser.add_argument("--output-dir", type=Path, default=Path("runs/quickstart/eval_ppo"))
    parser.add_argument("--seeds", nargs="+", type=int, default=None, help="Optional subset of evaluation seeds.")
    parser.add_argument("--max-steps", type=int, default=None, help="Optional shorter per-episode budget (<= frozen limit).")
    parser.add_argument("--stochastic", action="store_true", help="Sample actions instead of model.predict deterministic.")
    parser.add_argument("--device", default="cpu", help="Torch device for loading the model (default: cpu).")
    return parser


def evaluate(args: argparse.Namespace) -> Path:
    """Validate the model and task, evaluate the selected instances and return the report
    directory.

    核对模型与任务，评测所选实例并返回报告目录。
    """
    PPO = load_ppo()
    model_path = args.model
    if model_path.is_dir():
        model_path = model_path / "model.zip"
    manifest_path = _manifest_path(model_path)
    if not model_path.is_file() or not manifest_path.is_file():
        raise SystemExit(
            f"Expected a checkpoint and training_manifest.json from train_ppo.py under {model_path.parent}."
        )
    suite = quickstart_suite()
    try:
        manifest = read_training_manifest(model_path, suite)
    except ValueError as exc:
        raise SystemExit(f"{exc}. Use a matching model and manifest from train_ppo.py.") from exc
    model = PPO.load(str(model_path), device=args.device)

    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix="run-", dir=output.resolve()))
    frozen = directory / "frozen"
    instances = freeze_suite_instances(suite, frozen)["instances"]
    if args.seeds:
        available = {entry["seed"] for entry in instances}
        unknown = sorted(set(args.seeds) - available)
        if unknown:
            raise SystemExit(f"Seeds {unknown} are not in the quickstart suite; available: {sorted(available)}")
        instances = [entry for entry in instances if entry["seed"] in set(args.seeds)]
    tasks = [frozen / entry["path"] for entry in instances]

    destination = directory / "rl"
    traces = []
    for task, entry in zip(tasks, instances):
        with closing(RLBenchmark(task, execution_backend="symbolic")) as benchmark:
            try:
                coordinates = check_model(model, manifest, benchmark.env)
            except ValueError as exc:
                raise SystemExit(str(exc)) from exc
            policy = SemanticModelPolicy(
                model,
                coordinates,
                deterministic=not args.stochastic,
            )
            trace = run_rl_episode(
                benchmark,
                policy,
                seed=entry["seed"],
                max_steps=args.max_steps if args.max_steps is not None else entry["max_steps"],
            )
        if any(
            trace.metadata[key] != entry[key]
            for key in ("evaluation_protocol", "evaluation_config_digest")
        ):
            raise ValueError(f"Protocol or task mismatch for PPO evaluation, seed {entry['seed']}")
        traces.append(trace)

    write_suite_reports(destination, traces, replace(suite, interface="rl"),
                        input_files=tasks, baseline_id="ppo")
    print(f"ppo evaluation: {len(traces)} episodes, {sum(trace.success for trace in traces)} task successes")
    print(f"checkpoint: {model_path}")
    print(f"deterministic: {not args.stochastic}")
    print(destination / "benchmark_report.md")
    return destination


def main() -> None:
    """Parse command-line arguments and run PPO evaluation.

    解析命令行参数并启动 PPO 评测。
    """
    args = build_parser().parse_args()
    evaluate(args)


if __name__ == "__main__":
    main()
