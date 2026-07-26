"""配置加载：将 build_config.yaml 解析为强类型配置对象。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import yaml

from .exceptions import VersionMappingError


@dataclass
class ProxyConfig:
    enabled: bool = False
    http_proxy: str = ""
    https_proxy: str = ""
    git_proxy: str = ""
    cargo_proxy: str = ""

    def env(self) -> Dict[str, str]:
        """返回需要注入到子进程的代理环境变量。"""
        if not self.enabled:
            return {}
        out: Dict[str, str] = {}
        if self.http_proxy:
            out["http_proxy"] = self.http_proxy
            out["HTTP_PROXY"] = self.http_proxy
        if self.https_proxy:
            out["https_proxy"] = self.https_proxy
            out["HTTPS_PROXY"] = self.https_proxy
        return out


@dataclass
class RetryConfig:
    max_attempts: int = 3
    backoff_seconds: float = 30.0
    backoff_multiplier: float = 2.0
    transient_keywords: List[str] = field(default_factory=list)


@dataclass
class GitConfig:
    """远程仓库拉取策略（通用化：克隆/更新行为可配置）。

    - shallow         : 是否使用 --depth=1 浅克隆/浅拉取（减少下载体积）
    - update_existing : 本地已存在克隆时，是否仍 fetch 最新（False=复用本地、离线友好）
    - extra_clone_args: 额外 git clone 参数（如 --filter=blob:none）
    - extra_fetch_args: 额外 git fetch 参数
    """

    shallow: bool = True
    update_existing: bool = True
    extra_clone_args: List[str] = field(default_factory=list)
    extra_fetch_args: List[str] = field(default_factory=list)


@dataclass
class CodexCliConfig:
    repo: str = ""
    # 可选：指向本地已克隆的仓库目录；设置后跳过 clone/fetch，直接使用
    local_path: str = ""
    rust_toolchain: str = "stable"
    build_command: List[str] = field(default_factory=list)
    cargo_root_rel: str = "codex-rs"
    artifact_rel: str = "target/release/codex.exe"
    default_steps: List[str] = field(default_factory=list)


@dataclass
class CodexDesktopConfig:
    package_family: str = "OpenAI.Codex"
    winget_id: str = "OpenAI.Codex"
    target_version: str = "latest"
    strategy: str = "msstore"
    external_app_root: str = ""
    imported_dir_name: str = "codex-desktop-source"
    source_exe_name: str = "Codex.exe"


@dataclass
class RjCodexConfig:
    repo: str = ""
    # 可选：指向本地已克隆的仓库目录；设置后跳过 clone/fetch，直接使用
    local_path: str = ""
    build_command: List[str] = field(default_factory=list)
    build_env: Dict[str, str] = field(default_factory=dict)
    skill_md_rel: str = "docs/build/skills/rj-codex-windows/SKILL.md"
    expected_artifacts: List[str] = field(default_factory=list)


@dataclass
class VersionMapping:
    """单个 rj-codex 版本对应的 codex-cli / desktop 映射。"""

    codex_cli_ref: str = ""
    codex_cli_pre_patched: bool = False
    codex_desktop_version: str = "latest"
    rj_codex_ref: str = "main"


@dataclass
class BuildConfig:
    raw: Dict[str, Any] = field(default_factory=dict)
    workspace_root: str = ""
    work_dir: str = ""
    rj_codex_bak: str = ""
    proxy: ProxyConfig = field(default_factory=ProxyConfig)
    retry: RetryConfig = field(default_factory=RetryConfig)
    git: GitConfig = field(default_factory=GitConfig)
    codex_cli: CodexCliConfig = field(default_factory=CodexCliConfig)
    codex_desktop: CodexDesktopConfig = field(default_factory=CodexDesktopConfig)
    rj_codex: RjCodexConfig = field(default_factory=RjCodexConfig)
    version_matrix: Dict[str, VersionMapping] = field(default_factory=dict)
    default_version: str = ""
    # 配置文件所在项目的根目录（通用基准，避免硬编码特定盘符）
    project_root: str = ""

    @staticmethod
    def load(path: str) -> "BuildConfig":
        with open(path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}

        # 项目根目录：本配置文件位于 <project>/config/build_config.yaml，
        # 其两级父目录即为项目根。留空 workspace.root 时以此为基准，做到通用。
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(path)))
        ws = data.get("workspace", {})
        git_raw = data.get("git", {}) or {}
        proxy = ProxyConfig(**(data.get("proxy", {}) or {}))
        retry_raw = data.get("retry", {})
        cli_raw = data.get("codex_cli", {})
        desktop_raw = data.get("codex_desktop", {})
        rj_raw = data.get("rj_codex", {})

        matrix: Dict[str, VersionMapping] = {}
        for ver, m in (data.get("version_matrix", {}) or {}).items():
            cli = m.get("codex_cli", {})
            desk = m.get("codex_desktop", {})
            rj = m.get("rj_codex", {})
            matrix[str(ver)] = VersionMapping(
                codex_cli_ref=cli.get("ref", ""),
                codex_cli_pre_patched=bool(cli.get("pre_patched", False)),
                codex_desktop_version=str(desk.get("version", "latest")),
                rj_codex_ref=rj.get("ref", "main"),
            )

        # 工作目录：留空默认 <project_root>/.build-work；支持绝对路径或相对 root
        workspace_root = ws.get("root") or project_root
        work_dir_raw = ws.get("work_dir") or ".build-work"
        if os.path.isabs(work_dir_raw):
            work_dir = os.path.abspath(work_dir_raw)
        else:
            work_dir = os.path.abspath(os.path.join(workspace_root, work_dir_raw))
        rj_codex_bak = ws.get("rj_codex_bak") or ""

        cfg = BuildConfig(
            raw=data,
            workspace_root=workspace_root,
            work_dir=work_dir,
            rj_codex_bak=rj_codex_bak,
            proxy=proxy,
            retry=RetryConfig(
                max_attempts=retry_raw.get("max_attempts", 3),
                backoff_seconds=float(retry_raw.get("backoff_seconds", 30)),
                backoff_multiplier=float(retry_raw.get("backoff_multiplier", 2.0)),
                transient_keywords=retry_raw.get("transient_keywords", []) or [],
            ),
            git=GitConfig(
                shallow=bool(git_raw.get("shallow", True)),
                update_existing=bool(git_raw.get("update_existing", True)),
                extra_clone_args=git_raw.get("extra_clone_args", []) or [],
                extra_fetch_args=git_raw.get("extra_fetch_args", []) or [],
            ),
            codex_cli=CodexCliConfig(
                repo=cli_raw.get("repo", ""),
                local_path=cli_raw.get("local_path", "") or "",
                rust_toolchain=cli_raw.get("rust_toolchain", "stable"),
                build_command=cli_raw.get("build_command", []),
                cargo_root_rel=cli_raw.get("cargo_root_rel", "codex-rs"),
                artifact_rel=cli_raw.get("artifact_rel", "target/release/codex.exe"),
                default_steps=cli_raw.get("adaptations", {}).get("default_steps", []),
            ),
            codex_desktop=CodexDesktopConfig(**(desktop_raw or {})),
            rj_codex=RjCodexConfig(
                repo=rj_raw.get("repo", ""),
                local_path=rj_raw.get("local_path", "") or "",
                build_command=rj_raw.get("build_command", []),
                build_env=rj_raw.get("build_env", {}) or {},
                skill_md_rel=rj_raw.get(
                    "skill_md_rel", "docs/build/skills/rj-codex-windows/SKILL.md"
                ),
                expected_artifacts=rj_raw.get("expected_artifacts", []) or [],
            ),
            version_matrix=matrix,
            default_version=data.get("default_version", ""),
            project_root=project_root,
        )
        return cfg

    def mapping_for(self, version: str) -> VersionMapping:
        """解析目标 rj-codex 版本对应的版本映射。"""
        if version in self.version_matrix:
            return self.version_matrix[version]
        if self.default_version and self.default_version in self.version_matrix:
            return self.version_matrix[self.default_version]
        raise VersionMappingError(
            f"版本矩阵中找不到版本 {version!r} 的映射，请在 build_config.yaml 的 "
            f"version_matrix 中声明。"
        )

    def set_work_dir(self, value: str) -> None:
        """运行时覆盖工作目录（CLI 传入）。支持绝对路径或相对 project_root。"""
        if not value:
            return
        self.work_dir = (
            os.path.abspath(value)
            if os.path.isabs(value)
            else os.path.abspath(os.path.join(self.project_root, value))
        )

    def set_local_path(self, kind: str, value: str) -> None:
        """运行时覆盖某仓库的本地路径（CLI 传入）。"""
        if not value:
            return
        absv = (
            os.path.abspath(value)
            if os.path.isabs(value)
            else os.path.abspath(os.path.join(self.project_root, value))
        )
        if kind == "codex-cli":
            self.codex_cli.local_path = absv
        elif kind == "rj-codex":
            self.rj_codex.local_path = absv

    def summary_lines(self) -> List[str]:
        """返回人类可读的配置摘要，便于运行前确认路径与策略。"""
        return [
            f"项目根目录 : {self.project_root}",
            f"工作目录   : {self.work_dir}",
            f"git 策略   : shallow={self.git.shallow}, "
            f"update_existing={self.git.update_existing}",
            f"codex-cli  : repo={self.codex_cli.repo or '未配置'}, "
            f"local={self.codex_cli.local_path or '否'}",
            f"rj-codex   : repo={self.rj_codex.repo or '未配置'}, "
            f"local={self.rj_codex.local_path or '否'}",
            f"默认版本   : {self.default_version}",
        ]

    def resolve_path(self, p: str) -> str:
        """把配置中的路径按 workspace.root 做相对解析；空串原样返回。"""
        if not p:
            return ""
        if os.path.isabs(p):
            return p
        base = self.workspace_root or os.getcwd()
        return os.path.normpath(os.path.join(base, p))
