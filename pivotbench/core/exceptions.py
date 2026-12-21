"""Core exception definitions: provide clear error types for different subsystems.

核心异常定义：为不同子系统提供清晰的错误类型。
"""

from __future__ import annotations


class PivotBenchError(Exception):
    """Base class for all project-specific exceptions.

    项目所有自定义异常的基类。
    """

    def __init__(self, message: str, *, context: dict[str, object] | None = None) -> None:
        """Store the error message and optional context.

        保存错误信息与可选上下文。
        """
        super().__init__(message)
        self.message = message
        self.context = context or {}

    def __str__(self) -> str:
        """Return a clear exception text.

        返回清晰的异常文本。
        """
        if not self.context:
            return self.message
        return f"{self.message} | context={self.context}"


class EnvError(PivotBenchError):
    """Environment-related exception.

    环境相关异常。
    """


class ConfigError(PivotBenchError):
    """Configuration-related exception.

    配置相关异常。
    """
