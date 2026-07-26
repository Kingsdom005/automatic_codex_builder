"""阶段三：编译锐捷 rj-codex（bs5189-web/rj-codex）。

流程：
  1) preflight : 校验 node / npm / 仓库配置
  2) prepare   : 克隆仓库 -> 安装依赖 -> 把 codex-desktop 快照与 codex.exe 落入 vendor
  3) build     : 注入 Windows 打包环境变量并执行 scripts/build-windows.mjs
  4) verify    : 校验 dist 产物（installer / zip / yml / test-app）

失败时会把错误日志写入 ctx.errors，由 orchestrator 调用 SkillUpdaterAgent 总结并优化 SKILL.md。
"""

from __future__ import annotations

import os
import shutil
from typing import List

from ..core.context import BuildContext
from ..core.exceptions import BuildError, PreflightError
from ..core.registry import register
from .base import BuildModule


@register("rj-codex")
class RjCodexBuilder(BuildModule):
    def name(self) -> str:
        return "rj-codex"

    def _repo_dir(self, ctx: BuildContext) -> str:
        return os.path.join(ctx.config.work_dir, "rj-codex-src")

    def _repo(self, ctx: BuildContext) -> str:
        """解析仓库目录：优先使用配置/CLI 指定的本地仓库目录，否则用克隆目录。"""
        cfg = ctx.config.rj_codex
        if getattr(cfg, "local_path", ""):
            local = ctx.config.resolve_path(cfg.local_path)
            if os.path.isdir(local):
                return local
            self.log.warning("配置的 local_path 不存在：%s，回退到克隆流程。", local)
        return self._repo_dir(ctx)

    def _vendor_app(self, ctx: BuildContext) -> str:
        return os.path.join(
            self._repo(ctx), "vendor", "codex-desktop", "windows", "current", "app"
        )

    def preflight(self, ctx: BuildContext) -> List[str]:
        warns: List[str] = []
        import shutil as _s

        for tool in ("node", "npm"):
            if not _s.which(tool):
                warns.append(f"缺少必需工具：{tool}")
        if not ctx.config.rj_codex.repo:
            warns.append("未配置 rj_codex.repo")
        if not ctx.mapping.rj_codex_ref:
            warns.append("版本矩阵缺少 rj_codex.ref")
        if warns:
            raise PreflightError("；".join(warns))
        return warns

    def _prepare_repo(self, ctx: BuildContext) -> None:
        runner = ctx.runner
        git_cfg = ctx.config.git
        cfg = ctx.config.rj_codex
        repo = self._repo(ctx)
        ref = ctx.mapping.rj_codex_ref

        # 已指定本地仓库目录：直接复用，跳过克隆/拉取（通用离线场景）
        if getattr(cfg, "local_path", "") and os.path.isdir(repo):
            self.log.info("使用本地仓库目录（跳过远程拉取）：%s", repo)
        else:
            # 按需拉取：本地无 .git 则克隆；否则按 update_existing 决定是否 fetch
            if not os.path.exists(os.path.join(repo, ".git")):
                if os.path.exists(repo):
                    shutil.rmtree(repo)
                clone = ["git", "clone"]
                if git_cfg.shallow:
                    clone.append("--depth=1")
                clone += list(git_cfg.extra_clone_args)
                clone += [cfg.repo, repo]
                runner.run(
                    clone,
                    retries=ctx.config.retry.max_attempts - 1,
                    retry_keywords=ctx.config.retry.transient_keywords,
                )
                self.log.info("已克隆 rj-codex 仓库 -> %s", repo)
            elif git_cfg.update_existing:
                self.log.info("本地已有克隆，拉取最新：%s", repo)
            else:
                self.log.info("复用本地克隆（update_existing=false）：%s", repo)

            if git_cfg.update_existing or not os.path.exists(
                os.path.join(repo, ".git")
            ):
                fetch = ["git", "-C", repo, "fetch"]
                if git_cfg.shallow:
                    fetch.append("--depth=1")
                fetch += list(git_cfg.extra_fetch_args)
                fetch += ["origin", ref]
                runner.run(
                    fetch,
                    retries=ctx.config.retry.max_attempts - 1,
                    retry_keywords=ctx.config.retry.transient_keywords,
                )
                runner.run(["git", "-C", repo, "checkout", "--force", "FETCH_HEAD"])

        # 安装依赖（npm 走代理）
        runner.run(
            ["npm", "install"],
            cwd=repo,
            retries=ctx.config.retry.max_attempts - 1,
            retry_keywords=ctx.config.retry.transient_keywords,
        )
        ctx.rj_codex_repo_dir = repo

    def _stage_desktop_snapshot(self, ctx: BuildContext) -> None:
        """把阶段二导入的 Codex Desktop 快照与阶段一编译的 codex.exe 落到 vendor。"""
        if not ctx.codex_desktop_app_root:
            self.log.warning("未提供 Codex Desktop 快照，依赖仓库内置基线。")
            return
        vendor_app = self._vendor_app(ctx)
        if os.path.isdir(vendor_app):
            shutil.rmtree(vendor_app)
        os.makedirs(os.path.dirname(vendor_app), exist_ok=True)
        if not ctx.dry_run:
            shutil.copytree(ctx.codex_desktop_app_root, vendor_app, dirs_exist_ok=True)
        # 生成 manifest（与 build-windows.mjs 的 verifyWindowsSourceManifest 对齐）
        manifest = {
            "packageVersion": ctx.mapping.codex_desktop_version,
            "sourceExeName": ctx.config.codex_desktop.source_exe_name,
            "files": {},
        }
        import json

        if not ctx.dry_run:
            with open(
                os.path.join(os.path.dirname(vendor_app), "source-manifest.json"),
                "w",
                encoding="utf-8",
            ) as fh:
                json.dump(manifest, fh, indent=2, ensure_ascii=False)

        # 若阶段一产出 codex.exe，覆盖进 vendor 快照（使用我们适配编译的 CLI）
        if ctx.codex_cli_exe and os.path.exists(ctx.codex_cli_exe):
            target = os.path.join(
                vendor_app, "resources", ctx.config.codex_desktop.source_exe_name
            )
            if not ctx.dry_run:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copyfile(ctx.codex_cli_exe, target)
            self.log.info("已将编译的 codex.exe 覆盖进 vendor 快照。")

    def _build_env(self, ctx: BuildContext) -> dict:
        env = dict(ctx.config.rj_codex.build_env)
        # 使用我们编译的 CLI，不重编官方 codex
        env["RUIZHI_BUILD_CODEX"] = "0"
        env["RUIZHI_CODEX_CLIENT_VERSION"] = ctx.version
        # 直接指向导入的桌面快照，避免改仓库 config
        if ctx.codex_desktop_app_root:
            env["RUIZHI_WINDOWS_SOURCE_APP_ROOT"] = ctx.codex_desktop_app_root
        return env

    def run(self, ctx: BuildContext) -> None:
        self._prepare_repo(ctx)
        self._stage_desktop_snapshot(ctx)
        env = self._build_env(ctx)
        try:
            ctx.runner.run(
                list(ctx.config.rj_codex.build_command),
                cwd=self._repo(ctx),
                env_extra=env,
                retries=ctx.config.retry.max_attempts - 1,
                retry_keywords=ctx.config.retry.transient_keywords,
            )
        except Exception as exc:  # noqa: BLE001
            excerpt = getattr(exc, "stderr", str(exc))
            ctx.record_error("rj-codex", f"打包失败：{exc}", str(excerpt)[-2000:])
            raise

        # 收集产物
        artifacts = self._resolve_artifacts(ctx)
        ctx.rj_codex_artifacts = [a for a in artifacts if os.path.exists(a)]
        self.log.info("已产出 %d 个产物。", len(ctx.rj_codex_artifacts))

    def _resolve_artifacts(self, ctx: BuildContext) -> List[str]:
        repo = self._repo(ctx)
        out: List[str] = []
        for tpl in ctx.config.rj_codex.expected_artifacts:
            out.append(os.path.join(repo, tpl.replace("{version}", ctx.version)))
        return out

    def verify(self, ctx: BuildContext) -> bool:
        if ctx.dry_run:
            self.log.info("[dry-run] 跳过产物校验。")
            return True
        missing = [a for a in self._resolve_artifacts(ctx) if not os.path.exists(a)]
        if missing:
            self.log.error("缺少产物：%s", "; ".join(missing))
            return False
        return True
