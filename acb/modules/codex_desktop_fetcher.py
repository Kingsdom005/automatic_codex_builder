"""阶段二：获取 Codex Desktop（微软商店更新 + 固定快照导入）。

流程：
  1) preflight    : 校验 Windows / PowerShell / winget（msstore 策略）
  2) update       : 通过微软商店更新到目标版本（winget upgrade 或 Store 协议）
  3) locate       : 用 Get-AppxPackage 定位已安装包目录
  4) import_source: 复制 app 到工作目录，生成 sha256 source-manifest.json
  5) verify       : 校验 manifest 与 app.asar / exe 存在
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from typing import List

from ..core.context import BuildContext
from ..core.exceptions import BuildError, PreflightError
from ..core.registry import register
from .base import BuildModule


@register("codex-desktop")
class CodexDesktopFetcher(BuildModule):
    def name(self) -> str:
        return "codex-desktop"

    # ---- 路径 ----
    def _imported_dir(self, ctx: BuildContext) -> str:
        return os.path.join(ctx.config.work_dir, ctx.config.codex_desktop.imported_dir_name)

    def _manifest_path(self, ctx: BuildContext) -> str:
        return os.path.join(self._imported_dir(ctx), "source-manifest.json")

    # ---- 生命周期 ----
    def preflight(self, ctx: BuildContext) -> List[str]:
        warns: List[str] = []
        if sys.platform != "win32":
            warns.append(
                "当前非 Windows 平台，无法真正执行微软商店流程（可 dry-run 验证接线）"
            )
        import shutil as _s

        if not _s.which("powershell"):
            warns.append("缺少 powershell，无法定位/更新商店包")
        if ctx.config.codex_desktop.strategy == "msstore" and not _s.which("winget"):
            warns.append("msstore 策略需要 winget 来更新商店包")
        if ctx.config.codex_desktop.strategy == "external" and not (
            ctx.config.codex_desktop.external_app_root
            and os.path.isdir(ctx.config.codex_desktop.external_app_root)
        ):
            warns.append("external 策略需要有效的 external_app_root")
        if warns:
            # 非 Windows 或工具缺失时，仅告警，不阻断 dry-run 验证
            if sys.platform != "win32" or ctx.dry_run:
                return warns
            raise PreflightError("；".join(warns))
        return warns

    def _ps(self, ctx: BuildContext, script: str, check: bool = True):
        return ctx.runner.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            check=check,
        )

    def _update_via_store(self, ctx: BuildContext) -> str:
        cfg = ctx.config.codex_desktop
        if ctx.dry_run:
            self.log.info("[dry-run] 跳过微软商店更新。")
            return ""
        if cfg.target_version and cfg.target_version != "latest":
            self.log.info("目标版本固定为 %s，尝试更新/对齐。", cfg.target_version)
        else:
            self.log.info("目标版本=latest，更新到商店最新。")

        if cfg.strategy == "external":
            self.log.info("external 策略：跳过商店更新，直接使用指定目录。")
            return cfg.external_app_root

        # 优先 winget 更新
        try:
            self._ps(
                ctx,
                f'winget upgrade --id {cfg.winget_id} '
                "--accept-package-agreements --accept-source-agreements",
                check=False,
            )
        except Exception as exc:  # noqa: BLE001
            self.log.warning("winget 更新失败（可重试）：%s", exc)
        return ""

    def _locate(self, ctx: BuildContext) -> str:
        cfg = ctx.config.codex_desktop
        if cfg.strategy == "external":
            return cfg.external_app_root
        if ctx.dry_run:
            placeholder = os.path.join(ctx.config.work_dir, "fake-codex-desktop")
            self.log.info("[dry-run] 跳过商店定位，使用占位目录：%s", placeholder)
            return placeholder

        res = self._ps(
            ctx,
            f'$p = Get-AppxPackage -Name "{cfg.package_family}*"; '
            "if ($p) { $p.InstallLocation } else { \"\" }",
        )
        location = (res.stdout or "").strip()
        if not location or not os.path.isdir(location):
            raise BuildError(
                f"未找到已安装的 {cfg.package_family} 商店包，请确认已安装 Codex Desktop。"
            )
        self.log.info("定位到 Codex Desktop 安装目录：%s", location)
        return location

    @staticmethod
    def _sha256(path: str) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def _import_source(self, ctx: BuildContext, src_app_root: str) -> None:
        cfg = ctx.config.codex_desktop
        dest = self._imported_dir(ctx)
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        os.makedirs(dest, exist_ok=True)

        # 复制整个安装目录（含 resources/app.asar 与主程序 exe）
        self.log.info("导入 Codex Desktop 快照：%s -> %s", src_app_root, dest)
        if not ctx.dry_run:
            shutil.copytree(src_app_root, dest, dirs_exist_ok=True)

        # 生成 manifest：与 rj-codex build-windows.mjs verifyWindowsSourceManifest 对齐
        app_asar = os.path.join(dest, "resources", "app.asar")
        exe = os.path.join(dest, cfg.source_exe_name)
        manifest = {
            "packageVersion": ctx.mapping.codex_desktop_version,
            "sourceExeName": cfg.source_exe_name,
            "files": {},
        }
        if not ctx.dry_run:
            if os.path.exists(app_asar):
                manifest["files"]["resources/app.asar"] = {
                    "sha256": self._sha256(app_asar)
                }
            if os.path.exists(exe):
                manifest["files"][cfg.source_exe_name] = {"sha256": self._sha256(exe)}
        with open(self._manifest_path(ctx), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2, ensure_ascii=False)
        self.log.info("已生成 source-manifest.json")

    def run(self, ctx: BuildContext) -> None:
        self._update_via_store(ctx)
        location = self._locate(ctx)
        self._import_source(ctx, location)
        ctx.codex_desktop_app_root = self._imported_dir(ctx)

    def verify(self, ctx: BuildContext) -> bool:
        if ctx.dry_run:
            self.log.info("[dry-run] 跳过磁盘校验。")
            return True
        root = ctx.codex_desktop_app_root or self._imported_dir(ctx)
        app_asar = os.path.join(root, "resources", "app.asar")
        exe = os.path.join(root, ctx.config.codex_desktop.source_exe_name)
        manifest = self._manifest_path(ctx)
        ok = os.path.exists(app_asar) and os.path.exists(exe) and os.path.exists(manifest)
        if not ok:
            self.log.error("Codex Desktop 快照不完整：app.asar/exe/manifest 缺失。")
        return ok
