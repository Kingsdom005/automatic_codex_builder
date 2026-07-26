"""SkillUpdaterAgent：总结打包错误经验并自优化 Windows 打包 SKILL.md。

两种模式：
  - heuristic（默认）：基于内置知识库匹配已知错误模式，生成结构化经验。
  - llm（可选）：若提供 LLM 回调，则把错误摘录交给 LLM 生成优化建议。

更新策略：在 SKILL.md 末尾维护一个由本智能体托管的标记区块
（AUTO_BUILD_NOTES），重复运行会就地更新，不会无限堆叠。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, List, Optional

from ..core.context import BuildContext
from ..core.logging_utils import get_logger

log = get_logger("acb.agent.skill_updater")

AUTO_START = "<!-- AUTO_BUILD_NOTES_START -->"
AUTO_END = "<!-- AUTO_BUILD_NOTES_END -->"

# 内置错误知识库：每条提供匹配关键字、标题、修复建议、标签。
KNOWLEDGE_BASE = [
    {
        "id": "entry-point-bootstrap",
        "keywords": ["bootstrap.js", "early-bootstrap", "启动无响应", "main ="],
        "title": "打包后启动无响应：asar 入口应为 early-bootstrap.js",
        "fix": "在 scripts/windows-asar-overrides.mjs 的 refreshWindowsAsarBuildMetadata() "
        "中：当解包目录存在 .vite/build/early-bootstrap.js 时，把 package.json.main 改为该入口，"
        "并在运行时校验 asar 入口存在。",
        "tags": ["windows", "asar", "entrypoint"],
    },
    {
        "id": "locale-zh",
        "keywords": ["中文", "zh-CN", "defaultMessage", "locale"],
        "title": "中文界面三层处理",
        "fix": "patchWindowsDefaultLocale() 改 webview 默认 locale=zh-CN；"
        "patchWindowsFrontendLocalization() 用 zh-CN-*.js 回填 defaultMessage；"
        "preload 仅注入 locale 强制逻辑。",
        "tags": ["windows", "i18n"],
    },
    {
        "id": "sandbox-onboarding",
        "keywords": ["Windows 设置未完成", "重试 Windows 设置", "sandbox", "onboarding"],
        "title": "Windows sandbox onboarding 遮挡主界面",
        "fix": "在 windows-asar-overrides.mjs 增加 patchWindowsSandboxOnboardingBypass()，"
        "使 webview sandbox onboarding context.shouldShow=false。",
        "tags": ["windows", "sandbox"],
    },
    {
        "id": "product-mode-switcher",
        "keywords": ["产品模式", "工作 / Codex", "824038554", "Statsig", "切换菜单"],
        "title": "工作/Codex 切换菜单被 Statsig gate 隐藏",
        "fix": "新增 patchWindowsProductModeSwitcherVisibility()，把 gate 824038554 加入本地 "
        "native feature gate 允许列表。",
        "tags": ["windows", "statsig", "ui"],
    },
    {
        "id": "npm-network",
        "keywords": ["npm error", "ETIMEDOUT", "network is unreachable", "npm install"],
        "title": "npm install 网络失败",
        "fix": "开启 proxy（http_proxy/https_proxy 或 npm config set proxy），必要时换 registry "
        "或提高 retry.max_attempts。",
        "tags": ["network", "npm"],
    },
    {
        "id": "cargo-build",
        "keywords": ["could not compile", "cargo", "error: failed", "linker"],
        "title": "cargo 编译 codex-cli 失败",
        "fix": "降低并行度（CARGO_BUILD_JOBS=6）、关闭 LTO（CARGO_PROFILE_RELEASE_LTO=false）、"
        "使用稳定工具链；网络失败用 CARGO_NET_GIT_FETCH_WITH_CLI=true 走 git CLI 代理。",
        "tags": ["rust", "cargo"],
    },
    {
        "id": "msstore-acl",
        "keywords": ["WindowsApps", "ACL", "拒绝访问", "权限", "CreateProcessWithLogonW"],
        "title": "微软商店包 ACL 导致复制失败",
        "fix": "以管理员权限运行；或改用 winget 安装到可写目录；导入时只复制 resources/app.asar "
        "与主程序 exe，避免整体复制受限子目录。",
        "tags": ["windows", "msstore", "acl"],
    },
    {
        "id": "codex-version-mismatch",
        "keywords": ["版本不匹配", "重编 Codex CLI 版本", "client version"],
        "title": "重编 codex-cli 版本与桌面端不一致",
        "fix": "确保 codex-cli 分支/tag 与 Codex Desktop 内置 codex.exe 版本一致；"
        "将 stage1 编译产物覆盖进 vendor 快照前先比对版本。",
        "tags": ["version", "codex-cli"],
    },
]


@dataclass
class SkillUpdateResult:
    skill_md: str
    matched_ids: List[str]
    unmatched_count: int
    section_added: bool


class SkillUpdaterAgent:
    def __init__(self, llm_callback: Optional[Callable[[str], str]] = None):
        self.llm = llm_callback

    def _resolve_skill_md(self, ctx: BuildContext) -> str:
        if ctx.rj_codex_repo_dir:
            p = os.path.join(ctx.rj_codex_repo_dir, ctx.config.rj_codex.skill_md_rel)
            if os.path.exists(p):
                return p
        # 回退到参考快照
        p = os.path.join(ctx.config.rj_codex_bak, ctx.config.rj_codex.skill_md_rel)
        return p

    def _match(self, text: str) -> List[dict]:
        text_low = (text or "").lower()
        matched = []
        for item in KNOWLEDGE_BASE:
            if any(kw.lower() in text_low for kw in item["keywords"]):
                matched.append(item)
        return matched

    def update(self, ctx: BuildContext, success: bool) -> SkillUpdateResult:
        skill_md = self._resolve_skill_md(ctx)
        if not os.path.exists(skill_md):
            log.warning("未找到 SKILL.md：%s，跳过自优化。", skill_md)
            return SkillUpdateResult(skill_md, [], 0, False)

        # 汇总错误与日志文本
        error_text = "\n".join(
            f"{e['stage']}: {e['message']}\n{e.get('excerpt', '')}" for e in ctx.errors
        )
        log_text = "\n".join(ctx.logs[-200:])  # 最近 200 行
        corpus = f"{error_text}\n{log_text}"

        matched = self._match(corpus)
        matched_ids = [m["id"] for m in matched]

        section = self._render_section(ctx, success, matched, ctx.errors)
        self._write_section(skill_md, section)
        log.info(
            "SKILL.md 已优化：命中 %d 条经验，记录错误 %d 条。",
            len(matched),
            len(ctx.errors),
        )
        return SkillUpdateResult(skill_md, matched_ids, len(ctx.errors), True)

    def _render_section(
        self, ctx: BuildContext, success: bool, matched: List[dict], errors: List[dict]
    ) -> str:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        lines = [
            AUTO_START,
            "",
            f"## 自动构建经验沉淀（本智能体维护，更新于 {now}）",
            "",
            f"- 构建版本：`{ctx.version}`，整体结果：**{'成功' if success else '失败'}**",
            f"- 阶段结果："
            + "，".join(
                f"{name}={'OK' if r.success else 'FAIL'}"
                for name, r in ctx.stage_results.items()
            ),
            "",
        ]
        if matched:
            lines.append("### 命中的已知问题与修复")
            lines.append("")
            for m in matched:
                lines.append(f"- **{m['title']}** （tags: {', '.join(m['tags'])}）")
                lines.append(f"  - 修复：{m['fix']}")
            lines.append("")

        if errors:
            lines.append("### 本次错误记录（供跟进）")
            lines.append("")
            for e in errors:
                excerpt = (e.get("excerpt", "") or "").strip().replace("\n", " ")
                lines.append(f"- [{e['stage']}] {e['message']}")
                if excerpt:
                    lines.append(f"  - 摘录：{excerpt[:300]}")
            lines.append("")

        if self.llm:
            prompt = self._build_llm_prompt(ctx, success, matched, errors)
            try:
                suggestion = self.llm(prompt)
                if suggestion:
                    lines.append("### LLM 优化建议")
                    lines.append("")
                    lines.append(suggestion.strip())
                    lines.append("")
            except Exception as exc:  # noqa: BLE001
                log.warning("LLM 建议生成失败：%s", exc)

        lines.append(AUTO_END)
        return "\n".join(lines)

    def _build_llm_prompt(self, ctx, success, matched, errors) -> str:
        return (
            "你是 Windows 打包专家。以下是 rj-codex 自动构建的结果与错误，"
            "请总结可沉淀进 SKILL.md 的优化建议（要点式，中文）：\n"
            f"版本={ctx.version}，结果={'成功' if success else '失败'}\n"
            f"已知命中：{', '.join(m['title'] for m in matched)}\n"
            f"错误：{errors}"
        )

    def _write_section(self, skill_md: str, section: str) -> None:
        with open(skill_md, "r", encoding="utf-8") as fh:
            content = fh.read()
        if AUTO_START in content and AUTO_END in content:
            pattern = re.compile(
                re.escape(AUTO_START) + r".*?" + re.escape(AUTO_END), re.DOTALL
            )
            content = pattern.sub(section, content)
        else:
            content = content.rstrip() + "\n\n" + section + "\n"
        with open(skill_md, "w", encoding="utf-8") as fh:
            fh.write(content)
