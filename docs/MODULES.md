# 模块说明（MODULES）

每个阶段都遵循统一生命周期（`acb/core/base.py` 的 `BuildModule`）：

```
preflight(ctx) -> 告警列表    # 校验工具链/配置，独立验证入口
run(ctx)      -> 无           # 执行主流程，把产物路径写回 ctx
verify(ctx)   -> bool         # 校验产物是否达标
execute(ctx)  -> bool         # 编排三段，写回 stage 结果（基类提供）
```

---

## 阶段一：codex-cli（`modules/codex_cli_builder.py` + `modules/adapters`）

对应需求 (1)：每个新版本都需适配并自动编译。

- **preflight**：检查 `git/cargo/rustup`，校验 `codex_cli.repo` 与版本矩阵 ref。
- **run**：
  1. `_prepare_repo`：克隆 `bs5189-web/codex`，`fetch --depth=1` 并 checkout 目标 ref（支持分支/标签）。
  2. `_adapt`：若版本未 `pre_patched`，按 `default_steps` 调用适配库，把锐捷补丁打到源码（对齐 `build-windows.mjs` 的 `patchCodexCliSource`）。
  3. `_build`：注入 `RUSTUP_TOOLCHAIN`、关闭 LTO、放宽并行度与代理，执行 `cargo build --release -p codex-cli --bin codex`，复制 `codex.exe` 到 `work_dir/artifacts`。
- **verify**：`codex.exe` 存在并尝试 `codex.exe --version`。
- **适配库** `adapters/codex_cli_adapter.py`：每个补丁是一个幂等的 `@patch_step`，按版本组合启用：
  - `home_ruizhi_env`：home 目录优先 `RUIZHI_HOME`
  - `disable_openai_websockets`：内置 OpenAI provider 默认禁用 Responses WebSocket
  - `bundled_models`：用锐捷模型目录覆盖内置 `models.json`
  - `imagegen_skill`：覆盖内置 imagegen skill
  - `auth_issuer`：OAuth issuer 适配（按版本人工核对，tolerant）
  - 新增版本适配：在库中加一个 `@patch_step` 并在配置里引用即可。

---

## 阶段二：codex-desktop（`modules/codex_desktop_fetcher.py`）

对应需求 (2)：微软商店更新并固定快照。

- **preflight**：非 Windows 仅告警；检查 `powershell`；`msstore` 策略需 `winget`；`external` 策略需有效目录。
- **run**：
  1. `_update_via_store`：`winget upgrade --id OpenAI.Codex`（或 external 直接跳过）。
  2. `_locate`：`Get-AppxPackage -Name "OpenAI.Codex*"` 取 `InstallLocation`。
  3. `_import_source`：复制 app 到 `work_dir/codex-desktop-source`，生成 `source-manifest.json`（sha256 of `resources/app.asar` 与 exe），与 `build-windows.mjs` 的 `verifyWindowsSourceManifest` 对齐。
- **verify**：`app.asar` / exe / manifest 齐全。

> 该阶段产物在阶段三被复制到 `vendor/codex-desktop/windows/current/app`，从而被打包使用。

---

## 阶段三：rj-codex（`modules/rj_codex_builder.py`）

对应需求 (3)：打包并自优化 SKILL.md。

- **preflight**：检查 `node/npm`，校验 `rj_codex.repo` 与 ref。
- **run**：
  1. `_prepare_repo`：克隆 `bs5189-web/rj-codex`，checkout 目标 ref，`npm install`。
  2. `_stage_desktop_snapshot`：把阶段二的快照复制到 `vendor/codex-desktop/windows/current/app` 并写 manifest；若阶段一产出 `codex.exe`，覆盖进 `resources/codex.exe`（使用我们适配编译的 CLI）。
  3. `_build_env`：注入 `RUIZHI_BUILD_CODEX=0`（用我们编译的 CLI，不重编官方）、`RUIZHI_CODEX_CLIENT_VERSION`、代理与缓存变量，执行 `node scripts/build-windows.mjs`。
  4. 失败则把错误日志写入 `ctx.errors` 并上抛，交给编排器调用技能自优化。
- **verify**：`dist/installer/Ruizhi-Setup-{version}.exe`、`*.zip`、`latest.yml`、`dist/test-app-{version}/ChatGPT.exe` 齐全。

---

## 智能体：SkillUpdaterAgent（`agents/skill_updater.py`）

- 汇总 `ctx.errors` 与最近日志，与内置知识库（`KNOWLEDGE_BASE`）按关键字匹配已知问题（移包入口、中文三层、sandbox、产品模式菜单、npm/cargo 网络、商店 ACL、版本错位等）。
- 在 SKILL.md 末尾维护标记区块 `<!-- AUTO_BUILD_NOTES_START --> ... END -->`，重复运行就地更新、不堆叠。
- 可选 `llm_callback`：把错误交给 LLM 生成优化建议并追加（无网络时纯启发式也能用）。

## 智能体：PlannerAgent / BuildOrchestrator

- `PlannerAgent.plan()`：解析版本矩阵，产出有序阶段列表与决策备注。
- `BuildOrchestrator.run()`：构造上下文与共享 `CommandRunner`，阶段级重试，产物跨阶段传递，最终调用 `SkillUpdaterAgent` 并输出构建报告。
