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
class CodexCliConfig:
    repo: str = ""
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
    codex_cli: CodexCliConfig = field(default_factory=CodexCliConfig)
    codex_desktop: CodexDesktopConfig = field(default_factory=CodexDesktopConfig)
    rj_codex: RjCodexConfig = field(default_factory=RjCodexConfig)
    version_matrix: Dict[str, VersionMapping] = field(default_factory=dict)
    default_version: str = ""

    @staticmethod
    def load(path: str) -> "BuildConfig":
        with open(path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}

        ws = data.get("workspace", {})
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

        cfg = BuildConfig(
            raw=data,
            workspace_root=ws.get("root", ""),
            work_dir=ws.get("work_dir", ""),
            rj_codex_bak=ws.get("rj_codex_bak", ""),
            proxy=proxy,
            retry=RetryConfig(
                max_attempts=retry_raw.get("max_attempts", 3),
                backoff_seconds=float(retry_raw.get("backoff_seconds", 30)),
                backoff_multiplier=float(retry_raw.get("backoff_multiplier", 2.0)),
                transient_keywords=retry_raw.get("transient_keywords", []) or [],
            ),
            codex_cli=CodexCliConfig(
                repo=cli_raw.get("repo", ""),
                rust_toolchain=cli_raw.get("rust_toolchain", "stable"),
                build_command=cli_raw.get("build_command", []),
                cargo_root_rel=cli_raw.get("cargo_root_rel", "codex-rs"),
                artifact_rel=cli_raw.get("artifact_rel", "target/release/codex.exe"),
                default_steps=cli_raw.get("adaptations", {}).get("default_steps", []),
            ),
            codex_desktop=CodexDesktopConfig(**(desktop_raw or {})),
            rj_codex=RjCodexConfig(
                repo=rj_raw.get("repo", ""),
                build_command=rj_raw.get("build_command", []),
                build_env=rj_raw.get("build_env", {}) or {},
                skill_md_rel=rj_raw.get(
                    "skill_md_rel", "docs/build/skills/rj-codex-windows/SKILL.md"
                ),
                expected_artifacts=rj_raw.get("expected_artifacts", []) or [],
            ),
            version_matrix=matrix,
            default_version=data.get("default_version", ""),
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

    def resolve_path(self, p: str) -> str:
        """把配置中的路径按 workspace.root 做相对解析。"""
        if os.path.isabs(p):
            return p
        base = self.workspace_root or os.getcwd()
        return os.path.normpath(os.path.join(base, p))
