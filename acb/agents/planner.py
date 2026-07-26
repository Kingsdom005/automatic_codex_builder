"""PlannerAgent：根据版本矩阵与请求决定执行计划。

职责（轻量“智能体”决策层）：
  - 解析目标 rj-codex 版本 -> 对应 codex-cli / codex-desktop / rj-codex ref
  - 产出有序阶段列表（默认 codex-cli -> codex-desktop -> rj-codex）
  - 标记需要适配/跳过的阶段，供 orchestrator 使用
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from ..core.config import BuildConfig
from ..core.exceptions import VersionMappingError
from ..core.logging_utils import get_logger

log = get_logger("acb.agent.planner")

DEFAULT_PLAN = ["codex-cli", "codex-desktop", "rj-codex"]


@dataclass
class BuildPlan:
    version: str
    stages: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def describe(self) -> str:
        return f"版本 {self.version} 计划：{' -> '.join(self.stages)} | " + "; ".join(
            self.notes
        )


class PlannerAgent:
    def plan(self, config: BuildConfig, version: str, stages: List[str] = None) -> BuildPlan:
        mapping = config.mapping_for(version)
        stages = stages or list(DEFAULT_PLAN)

        notes: List[str] = []
        if mapping.codex_cli_pre_patched:
            notes.append("codex-cli 该版本已自带补丁，跳过适配")
        else:
            notes.append(f"codex-cli 适配步骤：{', '.join(config.codex_cli.default_steps) or '无'}")

        if config.codex_desktop.strategy == "external":
            notes.append("codex-desktop 使用 external 目录，跳过商店更新")
        else:
            notes.append(
                f"codex-desktop 目标版本={mapping.codex_desktop_version}，走商店更新"
            )

        plan = BuildPlan(version=version, stages=stages, notes=notes)
        log.info("规划结果：%s", plan.describe())
        return plan
