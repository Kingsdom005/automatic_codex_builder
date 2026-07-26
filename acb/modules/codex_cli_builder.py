"""阶段一：编译锐捷 codex-cli（bs5189-web/codex 分支）。"""

from __future__ import annotations

import os
import shutil
from typing import List

from ..core.context import BuildContext
from ..core.exceptions import BuildError, CommandError, PreflightError
from ..core.registry import register
from .adapters import AdapterContext, run_steps
from .base import BuildModule


@register("codex-cli")
class CodexCliBuilder(BuildModule):
    """克隆锐捷 codex fork，按版本适配后 cargo 编译出 codex.exe。"""

    def name(self) -> str:
        return "codex-cli"

    # ---- 路径辅助 ----
    def _src_dir(self, ctx: BuildContext) -> str:
        return os.path.join(ctx.config.work_dir, "codex-cli-src")

    def _src(self, ctx: BuildContext) -> str:
        """解析源码目录：优先使用配置/CLI 指定的本地仓库目录，否则用克隆目录。"""
        cfg = ctx.config.codex_cli
        if getattr(cfg, "local_path", ""):
            local = ctx.config.resolve_path(cfg.local_path)
            if os.path.isdir(local):
                return local
            self.log.warning("配置的 local_path 不存在：%s，回退到克隆流程。", local)
        return self._src_dir(ctx)

    def _exe_out(self, ctx: BuildContext) -> str:
        return os.path.join(ctx.config.work_dir, "artifacts", "codex.exe")

    # ---- 生命周期 ----
    def preflight(self, ctx: BuildContext) -> List[str]:
        warns: List[str] = []
        import shutil as _s

        for tool in ("git", "cargo", "rustup"):
            if not _s.which(tool):
                warns.append(f"缺少必需工具：{tool}")
        if not ctx.config.codex_cli.repo:
            warns.append("未配置 codex_cli.repo")
        if not ctx.mapping.codex_cli_ref:
            warns.append("版本矩阵缺少 codex_cli.ref")
        if warns:
            raise PreflightError("；".join(warns))
        return warns

    def _prepare_repo(self, ctx: BuildContext) -> None:
        runner = ctx.runner
        cfg = ctx.config.codex_cli
        git_cfg = ctx.config.git
        ref = ctx.mapping.codex_cli_ref
        src = self._src(ctx)

        # 已指定本地仓库目录：直接复用，跳过克隆/拉取（通用离线场景）
        if getattr(cfg, "local_path", "") and os.path.isdir(src):
            self.log.info("使用本地仓库目录（跳过远程拉取）：%s", src)
            return

        # 按需拉取：本地无 .git 则克隆；否则按 update_existing 决定是否 fetch
        if not os.path.exists(os.path.join(src, ".git")):
            if os.path.exists(src):
                shutil.rmtree(src)
            clone = ["git", "clone"]
            if git_cfg.shallow:
                clone.append("--depth=1")
            clone += list(git_cfg.extra_clone_args)
            clone += [cfg.repo, src]
            runner.run(
                clone,
                retries=ctx.config.retry.max_attempts - 1,
                retry_keywords=ctx.config.retry.transient_keywords,
            )
            self.log.info("已克隆 codex-cli 仓库 -> %s", src)
        elif git_cfg.update_existing:
            self.log.info("本地已有克隆，拉取最新：%s", src)
        else:
            self.log.info("复用本地克隆（update_existing=false）：%s", src)
            return

        # 拉取并切到目标 ref（支持分支或 tag）
        if git_cfg.update_existing or not os.path.exists(os.path.join(src, ".git")):
            fetch = ["git", "-C", src, "fetch"]
            if git_cfg.shallow:
                fetch.append("--depth=1")
            fetch += list(git_cfg.extra_fetch_args)
            fetch += ["origin", ref]
            runner.run(
                fetch,
                retries=ctx.config.retry.max_attempts - 1,
                retry_keywords=ctx.config.retry.transient_keywords,
            )
            runner.run(["git", "-C", src, "checkout", "--force", "FETCH_HEAD"])

    def _adapt(self, ctx: BuildContext) -> None:
        if ctx.mapping.codex_cli_pre_patched:
            self.log.info("该版本 fork 已自带锐捷补丁，跳过适配。")
            return
        steps = ctx.config.codex_cli.default_steps
        if not steps:
            self.log.info("未配置适配步骤，跳过。")
            return
        if ctx.dry_run:
            self.log.info("[dry-run] 跳过适配补丁落地（仅记录步骤）：%s", steps)
            return
        adapter_ctx = AdapterContext(
            repo_root=self._src(ctx),
            rj_codex_bak=ctx.config.rj_codex_bak,
            codex_cli_version=ctx.version,
            toolchain=ctx.config.codex_cli.rust_toolchain,
        )
        applied = run_steps(steps, adapter_ctx)
        for a in applied:
            ctx.record_log(f"[adapt] {a}")

    def _build(self, ctx: BuildContext) -> None:
        runner = ctx.runner
        src = self._src(ctx)
        cargo_root = os.path.join(src, ctx.config.codex_cli.cargo_root_rel)
        cargo_env = {
            "RUSTUP_TOOLCHAIN": ctx.config.codex_cli.rust_toolchain,
            "CARGO_PROFILE_RELEASE_LTO": "false",
            "CARGO_PROFILE_RELEASE_CODEGEN_UNITS": "16",
            "CARGO_PROFILE_RELEASE_INCREMENTAL": "true",
            "CARGO_PROFILE_RELEASE_DEBUG": "0",
            "CARGO_BUILD_JOBS": "6",
            "CARGO_NET_GIT_FETCH_WITH_CLI": "true",
        }
        # 注入 cargo 代理
        if ctx.config.proxy.enabled and ctx.config.proxy.cargo_proxy:
            cargo_env["HTTP_PROXY"] = ctx.config.proxy.cargo_proxy
            cargo_env["HTTPS_PROXY"] = ctx.config.proxy.cargo_proxy

        # cargo 编译可能很慢，给足超时；按瞬时错误重试
        runner.timeout = max(runner.timeout, 3600)
        runner.run(
            list(ctx.config.codex_cli.build_command),
            cwd=cargo_root,
            env_extra=cargo_env,
            retries=ctx.config.retry.max_attempts - 1,
            retry_keywords=ctx.config.retry.transient_keywords,
        )

        built = os.path.join(cargo_root, ctx.config.codex_cli.artifact_rel)
        if ctx.dry_run:
            ctx.codex_cli_exe = self._exe_out(ctx)
            self.log.info("[dry-run] 跳过 cargo 编译与产物校验：%s", ctx.codex_cli_exe)
            return
        if not os.path.exists(built):
            raise BuildError(f"编译后未找到 codex.exe：{built}")
        os.makedirs(os.path.dirname(self._exe_out(ctx)), exist_ok=True)
        shutil.copyfile(built, self._exe_out(ctx))
        ctx.codex_cli_exe = self._exe_out(ctx)
        self.log.info("已编译 codex.exe -> %s", self._exe_out(ctx))

    def run(self, ctx: BuildContext) -> None:
        self._prepare_repo(ctx)
        self._adapt(ctx)
        self._build(ctx)

    def verify(self, ctx: BuildContext) -> bool:
        if ctx.dry_run:
            self.log.info("[dry-run] 跳过 codex.exe 存在性校验。")
            return True
        exe = ctx.codex_cli_exe or self._exe_out(ctx)
        if not exe or not os.path.exists(exe):
            self.log.error("codex.exe 不存在：%s", exe)
            return False
        # 尝试读取版本（容错，失败不阻塞）
        try:
            runner = ctx.runner
            res = runner.run([exe, "--version"], check=False)
            if res.ok:
                self.log.info("codex-cli 版本：%s", res.stdout.strip())
        except Exception as exc:  # noqa: BLE001
            self.log.warning("无法获取 codex-cli 版本（非阻塞）：%s", exc)
        return True
