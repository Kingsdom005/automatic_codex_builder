"""自动构建系统的异常层级。

所有自定义异常都继承自 ACBError，便于在 orchestrator 中统一捕获与分类。
"""


class ACBError(Exception):
    """所有自动构建错误的基类。"""


class PreflightError(ACBError):
    """环境/前置条件不满足（缺少工具、仓库不可达等）。"""


class CommandError(ACBError):
    """子进程执行失败。"""

    def __init__(self, message: str, returncode: int = None, stderr: str = ""):
        super().__init__(message)
        self.returncode = returncode
        self.stderr = stderr


class BuildError(ACBError):
    """构建阶段失败。"""

    def __init__(self, message: str, log_excerpt: str = ""):
        super().__init__(message)
        self.log_excerpt = log_excerpt


class AdaptationError(ACBError):
    """codex-cli 版本适配（补丁）失败：补丁点缺失或冲突。"""


class VersionMappingError(ACBError):
    """版本矩阵配置错误：缺少映射或 ref 非法。"""


class TransientError(ACBError):
    """可重试的瞬时错误（网络抖动、超时等）。"""
