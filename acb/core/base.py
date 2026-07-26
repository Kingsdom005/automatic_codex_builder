"""构建模块基类：每个阶段（codex-cli / codex-desktop / rj-codex）实现统一的生命周期。

放在 core 层，供 core.registry 与 modules 共同依赖，避免循环导入。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from .context import BuildContext
from .logging_utils import get_logger


class BuildModule(ABC):
    """所有构建阶段的统一抽象。

    生命周期：
        name()            -> 模块标识
        preflight(ctx)    -> 校验环境/前置条件（独立运行验证的核心）
        run(ctx)          -> 执行构建，写入 ctx 的产物路径
        verify(ctx)       -> 校验产物是否达标（可独立验证）
    """

    def __init__(self):
        self.log = get_logger(f"acb.module.{self.name()}")

    @abstractmethod
    def name(self) -> str:
        """模块名，用于注册与日志。"""

    @abstractmethod
    def preflight(self, ctx: BuildContext) -> List[str]:
        """校验前置条件，返回告警/缺失项列表（空列表表示通过）。"""

    @abstractmethod
    def run(self, ctx: BuildContext) -> None:
        """执行构建主流程，把产物路径写回 ctx。"""

    @abstractmethod
    def verify(self, ctx: BuildContext) -> bool:
        """校验产物，返回是否通过。"""

    def execute(self, ctx: BuildContext) -> bool:
        """编排：preflight -> run -> verify，并写回 stage 结果。"""
        self.log.info("==== 阶段 [%s] 开始 ====", self.name())
        warnings = self.preflight(ctx)
        for w in warnings:
            self.log.warning("preflight: %s", w)
        try:
            self.run(ctx)
        except Exception as exc:  # noqa: BLE001
            ctx.record_error(self.name(), f"运行失败：{exc}", str(exc))
            ctx.set_stage(self.name(), False, str(exc))
            self.log.error("阶段 [%s] 失败：%s", self.name(), exc)
            return False

        ok = self.verify(ctx)
        ctx.set_stage(self.name(), ok, "" if ok else "verify 未通过")
        self.log.info("==== 阶段 [%s] %s ====", self.name(), "完成" if ok else "校验失败")
        return ok
