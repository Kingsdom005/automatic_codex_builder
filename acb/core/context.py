"""构建上下文：在模块之间传递路径、版本、产物与日志。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .config import BuildConfig, VersionMapping


@dataclass
class StageResult:
    name: str
    success: bool
    message: str = ""
    outputs: Dict[str, str] = field(default_factory=dict)


@dataclass
class BuildContext:
    """贯穿整个构建流程的共享上下文。"""

    config: BuildConfig
    version: str
    mapping: VersionMapping
    dry_run: bool = False

    # 各阶段产物路径（模块按需写入，下游读取）
    codex_cli_exe: Optional[str] = None          # 编译出的 codex.exe
    codex_desktop_app_root: Optional[str] = None  # 固定/导入的 Codex Desktop 目录
    rj_codex_repo_dir: Optional[str] = None       # 克隆的 rj-codex 仓库目录
    rj_codex_artifacts: List[str] = field(default_factory=list)

    # 运行态：错误日志收集，供 SkillUpdaterAgent 总结
    errors: List[Dict[str, str]] = field(default_factory=list)
    logs: List[str] = field(default_factory=list)
    stage_results: Dict[str, StageResult] = field(default_factory=dict)

    # 由 orchestrator 注入的共享命令执行器（含代理/重试/dry-run）
    runner: Any = None

    def record_error(self, stage: str, message: str, excerpt: str = "") -> None:
        self.errors.append({"stage": stage, "message": message, "excerpt": excerpt})
        self.logs.append(f"[ERROR][{stage}] {message}")

    def record_log(self, message: str) -> None:
        self.logs.append(message)

    def set_stage(self, name: str, success: bool, message: str = "", outputs=None) -> None:
        self.stage_results[name] = StageResult(name, success, message, outputs or {})
