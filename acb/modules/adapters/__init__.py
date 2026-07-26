"""codex-cli 版本适配补丁库。

每个新版本的 codex-cli（bs5189-web/codex 分支）都可能需要把锐捷定制补丁打到
官方/上游源码上。这里把补丁抽象为可复用的“步骤”，按版本配置组合启用，做到
“每个新版本都能快速适配”。所有步骤幂等：已应用则跳过，补丁点缺失则报错（除非
标记为 tolerant）。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from ...core.exceptions import AdaptationError
from ...core.logging_utils import get_logger

log = get_logger("acb.adapter.codex_cli")


@dataclass
class AdapterContext:
    """补丁执行所需上下文。"""

    repo_root: str            # bs5189-web/codex 克隆根
    rj_codex_bak: str         # rj-codex-bak 参考快照（提供模型目录/技能源）
    codex_cli_version: str    # 目标 codex-cli 版本
    toolchain: str = "stable"


_PATCH_STEPS: Dict[str, Callable[[AdapterContext], str]] = {}


def patch_step(name: str):
    def deco(fn: Callable[[AdapterContext], str]) -> Callable[[AdapterContext], str]:
        _PATCH_STEPS[name] = fn
        return fn

    return deco


def available_steps() -> List[str]:
    return sorted(_PATCH_STEPS)


def run_steps(steps: List[str], ctx: AdapterContext) -> List[str]:
    applied: List[str] = []
    for s in steps:
        fn = _PATCH_STEPS.get(s)
        if fn is None:
            raise AdaptationError(f"未知适配步骤：{s}")
        desc = fn(ctx)
        applied.append(f"{s}: {desc}")
        log.info("已应用适配步骤 %s —— %s", s, desc)
    return applied


# ---------------------------------------------------------------------------
# 补丁工具
# ---------------------------------------------------------------------------

def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _write(path: str, content: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def _replace_once(source: str, old: str, new: str, label: str, tolerant: bool = False) -> str:
    if old in source:
        return source.replace(old, new, 1)
    if tolerant:
        return source
    raise AdaptationError(f"补丁点不存在：{label}")


def _replace_regex(
    source: str, pattern: str, repl: str, label: str, tolerant: bool = False
) -> str:
    if re.search(pattern, source, re.DOTALL):
        return re.sub(pattern, repl, source, count=1, flags=re.DOTALL)
    if tolerant:
        return source
    raise AdaptationError(f"补丁点不存在：{label}")


def _copy_if_changed(src: str, dst: str, label: str) -> None:
    if not os.path.exists(src):
        raise AdaptationError(f"缺少补丁源文件：{src}（{label}）")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    _write(dst, _read(src))


# ---------------------------------------------------------------------------
# 具体适配步骤（与 rj-codex build-windows.mjs 的 patchCodexCliSource 对齐）
# ---------------------------------------------------------------------------

@patch_step("home_ruizhi_env")
def _patch_home(ctx: AdapterContext) -> str:
    """让 codex home 优先使用 RUIZHI_HOME，锐捷默认 ~/.ruizhi。"""
    path = os.path.join(ctx.repo_root, "codex-rs", "utils", "home-dir", "src", "lib.rs")
    if not os.path.exists(path):
        raise AdaptationError(f"找不到 home-dir 源码：{path}")
    src = _read(path)
    if "RUIZHI_HOME" in src:
        return "已存在 RUIZHI_HOME 适配，跳过"
    marker_old = (
        'let codex_home_env = std::env::var("CODEX_HOME")\n'
        '        .ok()\n'
        '        .filter(|val| !val.is_empty());\n'
        '    find_codex_home_from_env(codex_home_env.as_deref())'
    )
    new = (
        'let codex_home_env = std::env::var("RUIZHI_HOME")\n'
        '        .ok()\n'
        '        .filter(|val| !val.is_empty())\n'
        '        .or_else(|| {\n'
        '            std::env::var("CODEX_HOME")\n'
        '                .ok()\n'
        '                .filter(|val| !val.is_empty())\n'
        '        });\n'
        '    find_codex_home_from_env(codex_home_env.as_deref())'
    )
    out = _replace_once(src, marker_old, new, "home RUIZHI_HOME 适配")
    _write(path, out)
    return "已注入 RUIZHI_HOME 优先解析"


@patch_step("disable_openai_websockets")
def _patch_ws(ctx: AdapterContext) -> str:
    """内置 OpenAI provider 默认禁用 Responses WebSocket。"""
    path = os.path.join(
        ctx.repo_root, "codex-rs", "model-provider-info", "src", "lib.rs"
    )
    if not os.path.exists(path):
        raise AdaptationError(f"找不到 model-provider-info 源码：{path}")
    src = _read(path)
    if "supports_websockets: false" in src:
        return "已禁用 Responses WebSocket，跳过"
    out = _replace_regex(
        src,
        r"(pub fn create_openai_provider\([\s\S]*?requires_openai_auth: true,[\s\S]*?)"
        r"supports_websockets: true,",
        r"\1supports_websockets: false,",
        "OpenAI provider Responses WebSocket 适配",
    )
    _write(path, out)
    return "已禁用 OpenAI provider Responses WebSocket"


@patch_step("bundled_models")
def _patch_models(ctx: AdapterContext) -> str:
    """用锐捷模型目录覆盖 codex 内置 models.json。"""
    catalog_src = os.path.join(
        ctx.rj_codex_bak, "resources", "models", "ruizhi-model-catalog.json"
    )
    if not os.path.exists(catalog_src):
        return "未找到锐捷模型目录源，跳过（需自定义模型目录时再补）"
    dst = os.path.join(ctx.repo_root, "codex-rs", "models-manager", "models.json")
    _copy_if_changed(catalog_src, dst, "bundled models")
    return "已覆盖内置模型目录"


@patch_step("imagegen_skill")
def _patch_imagegen(ctx: AdapterContext) -> str:
    """内置 imagegen skill 默认使用锐擎生图 helper。"""
    skill_src = os.path.join(
        ctx.rj_codex_bak, "resources", "skills", "imagegen", "SKILL.md"
    )
    if not os.path.exists(skill_src):
        return "未找到 imagegen skill 源，跳过"
    dst = os.path.join(
        ctx.repo_root,
        "codex-rs",
        "skills",
        "src",
        "assets",
        "samples",
        "imagegen",
        "SKILL.md",
    )
    _copy_if_changed(skill_src, dst, "imagegen skill")
    return "已覆盖内置 imagegen skill"


@patch_step("auth_issuer")
def _patch_issuer(ctx: AdapterContext) -> str:
    """把 OAuth issuer 指向锐捷登录基础地址（tolerant：不同版本差异大）。"""
    # 该补丁点随版本变化较大，仅做容错占位：若检测到 chatgpt.com 登录域名则提示人工核对。
    login_base = "https://chatgpt.com"
    found = False
    search_root = os.path.join(ctx.repo_root, "codex-rs")
    for root, _dirs, files in os.walk(search_root):
        for f in files:
            if f.endswith(".rs"):
                p = os.path.join(root, f)
                try:
                    text = _read(p)
                except Exception:  # noqa: BLE001
                    continue
                if login_base in text:
                    found = True
                    break
        if found:
            break
    if not found:
        return "未检测到上游登录域名，跳过 issuer 适配（fork 可能已处理）"
    return (
        "检测到上游登录域名，需按版本人工核对 auth issuer 适配"
        "（建议基于 bs5189-web/codex 该分支既有补丁）"
    )
