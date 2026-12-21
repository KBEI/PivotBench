"""Configuration utilities: support YAML loading, overrides, merging, and validation.

配置管理工具：支持 YAML 加载、覆盖、合并与验证。
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pivotbench.common.io import parse_yaml, read_yaml
from pivotbench.core.exceptions import ConfigError


def coerce_bool(value: Any, *, name: str = "value") -> bool:
    """Parse configuration booleans without treating the string ``"false"`` as true.

    解析布尔配置值，将字符串 false 正确识别为假。
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "on", "1"}:
            return True
        if lowered in {"false", "no", "off", "0"}:
            return False
    raise ConfigError(
        f"{name} must be a boolean",
        context={"name": name, "value": value, "type": type(value).__name__},
    )


def config_bool(
    mapping: dict[str, Any],
    key: str,
    default: bool = False,
    *,
    prefix: str = "",
) -> bool:
    """Read an optional boolean config value with strict string handling.

    读取可选的布尔配置项，严格校验字符串表示。
    """
    if key not in mapping or mapping[key] is None:
        return default
    name = f"{prefix}.{key}" if prefix else key
    return coerce_bool(mapping[key], name=name)


@dataclass(slots=True)
class Config:
    """Dictionary-backed configuration wrapper.

    字典配置包装器。
    """

    data: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        """Read a top-level configuration value.

        读取顶层配置值。
        """
        return self.data.get(key, default)

    def update(self, overrides: dict[str, Any]) -> None:
        """Merge overrides deeply in place.

        原地深度合并覆盖项。
        """
        self.data = merge_configs(self.data, overrides)


_GLOBAL_CONFIG = Config()


def validate_config(data: dict[str, Any]) -> None:
    """Validate that config is a dictionary with string keys.

    校验配置对象必须是字符串键字典。
    """
    if not isinstance(data, dict):
        raise ConfigError("configuration must be a mapping")
    for key in data:
        if not isinstance(key, str):
            raise ConfigError("configuration keys must be strings", context={"key": key})


def merge_configs(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge configuration dictionaries and return a new one.

    递归合并配置并返回新字典。
    """
    validate_config(base)
    validate_config(overrides)
    merged = deepcopy(base)
    for key, value in overrides.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = merge_configs(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def parse_cli_overrides(items: list[str]) -> dict[str, Any]:
    """Parse command-line overrides in key=value form.

    解析命令行中形如 key=value 的覆盖项。
    """
    result: dict[str, Any] = {}
    for item in items:
        if "=" not in item:
            raise ConfigError("override must use key=value format", context={"override": item})
        key, raw_value = item.split("=", 1)
        if not key:
            raise ConfigError("override key must not be empty")
        value: Any = raw_value
        try:
            value = parse_yaml(raw_value)
        except ImportError:  # pragma: no cover
            pass
        cursor = result
        parts = key.split(".")
        for part in parts[:-1]:
            cursor = cursor.setdefault(part, {})
        cursor[parts[-1]] = value
    return result


def load_yaml(path: str | Path) -> Config:
    """Load configuration from a YAML file.

    从 YAML 文件加载配置。
    """
    config_path = Path(path)
    if not config_path.exists():
        raise ConfigError("configuration file does not exist", context={"path": str(config_path)})
    try:
        data = read_yaml(config_path)
    except RuntimeError as exc:
        raise ConfigError("PyYAML is required to load YAML configs") from exc
    validate_config(data)
    return Config(data=data)


def load_config(path: str | Path, overrides: dict[str, Any] | None = None) -> Config:
    """Load configuration and apply optional overrides.

    加载配置并应用可选覆盖。
    """
    config = load_yaml(path)
    if overrides:
        config.update(overrides)
    set_config(config)
    return config


def apply_overrides(config: Config, overrides: dict[str, Any]) -> Config:
    """Return a new configuration with overrides applied.

    返回应用覆盖后的新配置。
    """
    return Config(data=merge_configs(config.data, overrides))


def get_config() -> Config:
    """Return the global configuration object.

    获取全局配置对象。
    """
    return _GLOBAL_CONFIG


def set_config(config: Config) -> None:
    """Set the global configuration object's data.

    设置全局配置对象内容。
    """
    validate_config(config.data)
    _GLOBAL_CONFIG.data = deepcopy(config.data)
