"""BuildOrchestrator：多智能体协同的总指挥。

协调三阶段构建模块 + SkillUpdaterAgent：
  - 按 PlannerAgent 的计划顺序执行各阶段
  - 阶段失败时按 retry 策略退避重试（阶段级重试，避免整条链路重跑）
  - 全部完成或失败后调用 SkillUpdaterAgent 总结错误/优化 SKILL.md
  - 支持 dry_run 全流程连通验证（不落地副作用）
"""

from __future__ import annotations

import time
from typing import Callable, List, Optional

from ..core.config import BuildConfig
from ..core.context import BuildContext
from ..core.logging_utils import get_logger
from ..core.registry import get_module
from ..core.runner import CommandRunner
from .planner import PlannerAgent
from .skill_updater import SkillUpdaterAgent

log = get_logger("acb.agent.orchestrator")


class BuildOrchestrator:
    def __init__(
        self,
        config: BuildConfig,
        llm_callback: Optional[Callable[[str], str]] = None,
        dry_run: bool = False,
    ):
        self.config = config
        self.dry_run = dry_run
        self.planner = PlannerAgent()
        self.skill_updater = SkillUpdaterAgent(llm_callback=llm_callback)

    def _make_context(self, version: str) -> BuildContext:
        mapping = self.config.mapping_for(version)
        ctx = BuildContext(
            config=self.config,
            version=version,
            mapping=mapping,
            dry_run=self.dry_run,
        )
        ctx.runner = CommandRunner(
            proxy_env=self.config.proxy.env(),
            timeout=3600,
            dry_run=self.dry_run,
        )
        return ctx

    def run_stage(self, ctx: BuildContext, stage: str) -> bool:
        """执行单个阶段，带阶段级重试。"""
        module_cls = get_module(stage)
        max_attempts = self.config.retry.max_attempts
        attempt = 0
        last_ok = False
        while attempt < max_attempts:
            attempt += 1
            log.info("阶段 [%s] 第 %d/%d 次尝试", stage, attempt, max_attempts)
            module = module_cls()
            last_ok = module.execute(ctx)
            if last_ok:
                return True
            if attempt < max_attempts:
                backoff = self.config.retry.backoff_seconds * (
                    self.config.retry.backoff_multiplier ** (attempt - 1)
                )
                log.warning("阶段 [%s] 失败，%ss 后重试", stage, backoff)
                if not self.dry_run:
                    time.sleep(backoff)
        return False

    def run(
        self,
        version: str = None,
        stages: List[str] = None,
        update_skill: bool = True,
    ) -> bool:
        version = version or self.config.default_version
        ctx = self._make_context(version)
        plan = self.planner.plan(self.config, version, stages)
        ctx.record_log(f"计划：{plan.describe()}")

        overall_ok = True
        for stage in plan.stages:
            ok = self.run_stage(ctx, stage)
            if not ok:
                overall_ok = False
                # 关键阶段失败即中断（三阶段强依赖）
                ctx.record_error(stage, "阶段失败且重试耗尽，中止后续阶段")
                break

        if update_skill:
            try:
                self.skill_updater.update(ctx, overall_ok)
            except Exception as exc:  # noqa: BLE001
                log.warning("SkillUpdaterAgent 运行异常（不阻断主流程）：%s", exc)

        self._report(ctx, overall_ok)
        return overall_ok

    def _report(self, ctx: BuildContext, ok: bool) -> None:
        log.info("==================== 构建报告 ====================")
        log.info("版本：%s  结果：%s", ctx.version, "成功" if ok else "失败")
        for name, r in ctx.stage_results.items():
            log.info("  - %s: %s", name, "OK" if r.success else f"FAIL ({r.message})")
        log.info("产物：codex-cli=%s", ctx.codex_cli_exe)
        log.info("产物：codex-desktop=%s", ctx.codex_desktop_app_root)
        log.info("产物：rj-codex 产物数=%d", len(ctx.rj_codex_artifacts))
        if ctx.errors:
            log.info("错误条目：%d", len(ctx.errors))
        log.info("==================================================")
