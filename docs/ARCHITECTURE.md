# 架构设计（ARCHITECTURE）

## 设计目标

| 目标 | 落地方式 |
| --- | --- |
| 工程化、可配置 | 全部参数集中在 `config/build_config.yaml`：版本矩阵、代理、重试策略、各阶段命令 |
| 模块独立可验证 | 每个阶段实现 `BuildModule` 的 `preflight/run/verify`，可单独跑 |
| 全量连通可测 | `BuildOrchestrator` 按 `PlannerAgent` 的计划顺序串起三阶段，dry-run 验证接线 |
| Windows 韧性 | `CommandRunner` 统一注入代理、超时、对“瞬时错误”按关键字重试并退避 |
| 自优化 | `SkillUpdaterAgent` 把错误匹配知识库后写回 SKILL.md，幂等可重跑 |

## 分层

```
                 ┌──────────────────────────────────────────┐
   CLI (cli.py)  │  all / codex-cli / codex-desktop / rj-codex│
                 └───────────────────┬──────────────────────┘
                                     │
                 ┌───────────────────▼──────────────────────┐
   智能体层       │  PlannerAgent → BuildOrchestrator → SkillUpdaterAgent │
                 └───────────┬───────────────┬──────────────┘
                             │               │
            ┌────────────────▼───┐   ┌───────▼────────────────┐
   模块层    │ codex-cli builder  │   │ codex-desktop fetcher  │  rj-codex builder
            └─────────┬──────────┘   └──────────┬─────────────┘
                      │                          │
            ┌─────────▼──────────┐   ┌──────────▼─────────────┐
   适配器    │ codex-cli 适配补丁库 │   │ 商店定位/导入/Manifest │
            └────────────────────┘   └────────────────────────┘
                             │
                 ┌───────────▼───────────┐
   核心层         │ config / context / runner / registry / exceptions │
                 └───────────────────────┘
```

## 关键数据流

1. `BuildConfig.load()` 解析 YAML → 强类型配置。
2. `PlannerAgent.plan()` 根据 `version_matrix` 解析目标版本的 codex-cli ref / desktop 版本 / rj-codex ref，产出有序阶段列表。
3. `BuildOrchestrator.run()` 构造 `BuildContext`（含共享 `CommandRunner`），依次执行各阶段：
   - **codex-cli** 产出 `ctx.codex_cli_exe`
   - **codex-desktop** 产出 `ctx.codex_desktop_app_root`
   - **rj-codex** 消费上游两个产物：把 desktop 快照与 codex.exe 落入 `vendor/codex-desktop/windows/current/app`，再执行 `node scripts/build-windows.mjs`，产出 `dist` 安装包。
4. 阶段失败按 `retry` 策略退避重试；耗尽则中断并进入第 5 步。
5. `SkillUpdaterAgent.update(ctx, success)` 汇总 `ctx.errors/logs`，匹配内置知识库，把经验写回 SKILL.md。

## 版本矩阵

`version_matrix` 是工程化的核心，强制三者在版本上对齐，避免脑补错配：

```yaml
version_matrix:
  "0.3.1442":
    codex_cli:    { ref: "ruizhi-0.3.1442", pre_patched: false }
    codex_desktop:{ version: "latest" }
    rj_codex:     { ref: "main" }
```

新增一个 rj-codex 版本时，只需在此追加一段映射，并（如需）在 `codex_cli.adaptations.default_steps` 或适配库 `adapters/codex_cli_adapter.py` 中补充该版本的适配步骤。

## 重试与代理

- `proxy.enabled=true` 时，`CommandRunner` 给所有子进程注入 `HTTP(S)_PROXY`；git/cargo 另有专用代理字段。
- `retry.transient_keywords` 命中的输出（超时、网络不可达、TLS 握手失败等）触发重试，退避 = `backoff_seconds * backoff_multiplier^(n-1)`。
- 阶段级重试：单阶段失败最多重试 `max_attempts` 次，避免整条链路重跑；关键阶段重试耗尽即中断。
