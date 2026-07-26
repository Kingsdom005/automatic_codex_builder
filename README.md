# automatic_codex_builder

自动化构建锐捷 **rj-codex** 的多智能体工作流（Python 实现）。

rj-codex 的构建分三步，且 Windows 环境下常因网络/编译/权限问题需要重试或代理：

1. **codex-cli** —— 基于 `bs5189-web/codex`（官方 codex 的锐捷改编分支）按版本编译出 `codex.exe`，并对每个新版本做适配补丁。
2. **codex-desktop** —— 通过微软商店更新并固定指定/最新 `Codex Desktop` 快照，复制到工作目录供打包使用。
3. **rj-codex** —— 基于 `bs5189-web/rj-codex` 执行 Windows 打包，并由智能体把错误经验沉淀、优化 `docs/build/skills/rj-codex-windows/SKILL.md`。

> 本仓库只实现“构建智能体”，不真正执行打包（按需求无需运行打包）。所有命令均支持 `--dry-run` 仅验证逻辑与接线。

---

## 特性

- **工程化、可配置**：三阶段、版本矩阵、代理、重试退避全部在 `config/build_config.yaml` 中声明。
- **模块化、可独立验证**：每个阶段是一个 `BuildModule`，可单独 `preflight -> run -> verify`。
- **多智能体编排**：`PlannerAgent` 规划、`BuildOrchestrator` 协调重试与产物传递、`SkillUpdaterAgent` 总结错误并自优化 SKILL.md。
- **韧性**：所有子进程统一走 `CommandRunner`，内置代理注入、超时、瞬时错误重试与退避。
- **自优化**：打包失败/成功都会把匹配到的已知问题与修复写回 SKILL.md（带标记区块，幂等可重跑）。
- **可测试**：`--dry-run` 全流程连通验证 + `tests/` 单元测试（适配幂等、SKILL.md 沉淀、重试逻辑、配置解析）。

## 目录结构

```
automatic_codex_builder/
├── config/build_config.yaml      # 主配置：三阶段 / 版本矩阵 / 代理 / 重试
├── acb/
│   ├── core/                     # 配置、上下文、命令执行器、异常、日志、注册表
│   │   ├── base.py               # BuildModule 基类（生命周期）
│   │   ├── config.py             # 强类型配置加载
│   │   ├── context.py            # BuildContext 跨模块共享上下文
│   │   ├── runner.py             # CommandRunner（代理/超时/重试/dry-run）
│   │   └── registry.py           # 模块注册表
│   ├── modules/                  # 三个构建阶段
│   │   ├── codex_cli_builder.py  # 阶段一
│   │   ├── codex_desktop_fetcher.py # 阶段二
│   │   ├── rj_codex_builder.py   # 阶段三
│   │   └── adapters/             # codex-cli 版本适配补丁库（可扩展）
│   ├── agents/                   # 智能体层
│   │   ├── planner.py            # 规划
│   │   ├── orchestrator.py       # 编排（重试+产物传递+技能自优化）
│   │   └── skill_updater.py      # 错误经验沉淀与 SKILL.md 优化
│   └── cli.py                    # 命令行入口
├── tests/                        # 单元测试（可独立验证 + 连通测试）
└── docs/                         # ARCHITECTURE / MODULES / RUNBOOK
```

## 快速开始

```powershell
cd d:\rj_codex_build\automatic_codex_builder
pip install -r requirements.txt

# 1) 环境工具检测
python -m acb.cli verify-env

# 2) 全量连通验证（不落地副作用）
python -m acb.cli all --dry-run

# 3) 独立运行某阶段（例如只看 codex-cli 逻辑）
python -m acb.cli codex-cli --dry-run

# 4) 真实全量构建（会触发 git clone / cargo 编译 / 商店更新 / 打包）
python -m acb.cli all

# 5) 仅手动触发 SKILL.md 经验沉淀
python -m acb.cli skill-update
```

## 测试

```powershell
python -m unittest discover -s tests -p "test_*.py"
```

详见 `docs/ARCHITECTURE.md`、`docs/MODULES.md`、`docs/RUNBOOK.md`。
