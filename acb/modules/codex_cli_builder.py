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
        src = self._src_dir(ctx)
        ref = ctx.mapping.codex_cli_ref
        if not os.path.exists(os.path.join(src, ".git")):
            if os.path.exists(src):
                shutil.rmtree(src)
            runner.run(
                ["git", "clone", "--filter=blob:none", ctx.config.codex_cli.repo, src],
                retries=ctx.config.retry.max_attempts - 1,
                retry_keywords=ctx.config.retry.transient_keywords,
            )
        # 拉取指定 ref（支持分支或 tag）
        runner.run(
            ["git", "-C", src, "fetch", "--depth=1", "origin", ref],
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
            repo_root=self._src_dir(ctx),
            rj_codex_bak=ctx.config.rj_codex_bak,
            codex_cli_version=ctx.version,
            toolchain=ctx.config.codex_cli.rust_toolchain,
        )
        applied = run_steps(steps, adapter_ctx)
        for a in applied:
            ctx.record_log(f"[adapt] {a}")

    def _build(self, ctx: BuildContext) -> None:
        runner = ctx.runner
        src = self._src_dir(ctx)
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
