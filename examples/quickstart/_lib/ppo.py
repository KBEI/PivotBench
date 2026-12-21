"""PPO training and evaluation helpers. The model predicts a public catalog index, which maps to
structured action coordinates. The manifest preserves the catalog for validation.

PPO 训练和评测共用的辅助函数。模型预测公开目录中的动作编号，环境接收对应的结构化坐标。清单保存目录以供评测时核对。
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any


def load_ppo():
    """Only load optional RL dependencies when a user starts training or evaluation.

    启动训练或评测时再加载可选的 RL 依赖。
    """
    try:
        from stable_baselines3 import PPO
    except ModuleNotFoundError as exc:
        if exc.name not in {"stable_baselines3", "gymnasium", "torch"}:
            raise
        raise SystemExit(f'Missing {exc.name}. Run python -m pip install ".[rl]"') from exc
    return PPO


def checkpoint_hash(path: Path) -> str:
    """Compute the checkpoint's SHA-256 digest in chunks.

    分块读取检查点文件，计算 SHA-256 摘要。
    """
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


_PPO_FORMAT = {"schema_version": 1, "framework": "stable-baselines3", "algorithm": "PPO"}


def check_output(directory: Path) -> None:
    """Fail before training, even when only one file of an earlier run survives.

    训练前检查输出目录，即使上次运行只留下一份文件也停止。
    """
    directory.mkdir(parents=True, exist_ok=True)
    for name in ("model.zip", "training_manifest.json"):
        path = directory / name
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Refusing to overwrite {path}")


def save_checkpoint(directory: Path, model: Any, metadata: dict[str, Any]) -> tuple[Path, Path]:
    """Prepare the pair first, then create each file exclusively, including on a late conflict.

    先准备好两个文件，再逐一独占创建，避免覆盖其他进程刚写入的文件。
    """
    check_output(directory)
    checkpoint = directory / "model.zip"
    manifest = directory / "training_manifest.json"
    with TemporaryDirectory(prefix=".ppo-", dir=directory) as staging:
        staged = Path(staging) / checkpoint.name
        model.save(str(staged))
        record = {
            **metadata, **_PPO_FORMAT,
            "checkpoint_sha256": checkpoint_hash(staged),
            "policy": "MlpPolicy",
            "training_seed": model.seed,
            "timesteps": int(model.num_timesteps),
            "device": str(model.device),
            "python": platform.python_version(),
            "platform": {"system": platform.system(), "machine": platform.machine()},
            "library_versions": {
                key: version(key.replace("_", "-"))
                for key in ("stable_baselines3", "torch", "gymnasium", "numpy")
            },
        }
        text = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        created = []
        try:
            with staged.open("rb") as source, checkpoint.open("xb") as target:
                created.append(checkpoint)
                shutil.copyfileobj(source, target)
            with manifest.open("x", encoding="utf-8", newline="\n") as stream:
                created.append(manifest)
                stream.write(text)
        except BaseException:
            for path in reversed(created):
                path.unlink(missing_ok=True)
            raise
    return checkpoint, manifest


def read_checkpoint(checkpoint: Path, expected: dict[str, Any]) -> dict[str, Any]:
    """Detect mixed or corrupt pairs before loading a checkpoint from a trusted source.

    加载可信来源的检查点前，检查模型与清单是否错配或损坏。
    """
    manifest = json.loads(checkpoint.with_name("training_manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Expected a training manifest object")
    for key, value in {**_PPO_FORMAT, **expected}.items():
        if manifest.get(key) != value:
            raise ValueError(f"Checkpoint mismatch: {key}")
    if manifest.get("checkpoint_sha256") != checkpoint_hash(checkpoint):
        raise ValueError("Checkpoint mismatch: checkpoint_sha256")
    return manifest


def check_training_run(model: Any, manifest: dict[str, Any]) -> None:
    """Check the model's training steps and seed against the manifest.

    核对模型的实际训练步数和训练种子是否与清单一致。
    """
    if model.num_timesteps != manifest.get("timesteps") or model.seed != manifest.get("training_seed"):
        raise ValueError("Checkpoint training steps or seed do not match the manifest")


def training_identity(suite: Any) -> dict[str, Any]:
    """Identify the training task independently of the evaluation seed.

    确定训练任务的身份，避免将评测种子纳入标识。
    """
    from pivotbench.core.protocol import evaluation_config_digest
    from pivotbench.envs.enterprise.scenario import load_scenario_config

    scenario, = suite.scenarios
    config = load_scenario_config(scenario.path, execution_backend="symbolic",
                                  max_steps=scenario.max_steps or suite.max_steps)
    return {
        **_PPO_FORMAT,
        "scenario_set": suite.scenario_set_identity, "suite_id": suite.suite_id,
        "suite_version": suite.suite_version, "scenario_id": config["scenario_id"],
        "training_backend": "symbolic", "training_config_digest": evaluation_config_digest(config),
    }


def read_training_manifest(checkpoint: Path, suite: Any) -> dict[str, Any]:
    """Check identity and file consistency before loading trusted model data.

    加载可信模型前，核对训练任务标识及文件的一致性。
    """
    return read_checkpoint(checkpoint, training_identity(suite))


def check_model(model: Any, manifest: dict[str, Any], env: Any) -> list[list[int]]:
    """Check the loaded checkpoint against both the manifest and the evaluation task.

    依据训练清单和评测任务核对已加载的检查点。
    """
    from gymnasium import spaces

    catalog = semantic_action_catalog(env)
    if (manifest.get("action_catalog") != catalog or model.action_space != spaces.Discrete(len(catalog))
            or manifest.get("raw_action_nvec") != env.action_space.nvec.tolist()):
        raise ValueError("Checkpoint action catalog does not match the task")
    if (model.observation_space != env.observation_space
            or manifest.get("observation_size") != env.observation_space.shape[0]):
        raise ValueError("Checkpoint observation space does not match the task")
    check_training_run(model, manifest)
    return [entry["coordinates"] for entry in catalog]


def semantic_action_catalog(raw_env: Any) -> list[dict[str, Any]]:
    """Return the unique structured action coordinates in catalog order.

    按目录顺序返回互不重复的结构化动作坐标。
    """
    entries: list[dict[str, Any]] = []
    seen: set[tuple[int, int, int, int]] = set()
    for template in raw_env.benchmark_actions:
        coordinates = tuple(int(value) for value in raw_env.codec.indices_from_template(template))
        if coordinates in seen:
            continue
        seen.add(coordinates)
        entries.append(
            {
                "index": len(entries),
                "coordinates": list(coordinates),
                "label": raw_env.codec.label_for_action(coordinates),
            }
        )
    return entries


class SemanticModelPolicy:
    """Adapt a catalog-index SB3 model to the PivotBench RL runner callback.

    将预测目录编号的 SB3 模型适配为 PivotBench 的 RL 策略回调。
    """

    def __init__(self, model: Any, coordinates: list[list[int]], *, deterministic: bool = True) -> None:
        self.model = model
        self.coordinates = [tuple(int(value) for value in item) for item in coordinates]
        self.deterministic = deterministic

    def __call__(self, observation: Any, info: dict[str, Any]) -> tuple[int, int, int, int]:
        action, _state = self.model.predict(observation, deterministic=self.deterministic)
        index = int(action)
        if not 0 <= index < len(self.coordinates):
            raise ValueError(f"model returned an out-of-range catalog index: {index}")
        return self.coordinates[index]
