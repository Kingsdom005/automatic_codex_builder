# 运维手册（RUNBOOK）

## 0. 前置条件

- Windows 10/11（codex-desktop 阶段必须在 Windows 上真实执行；其余阶段逻辑可在任意平台 dry-run）
- 工具链：`git`、`cargo`+`rustup`、`node`+`npm`、`powershell`、`winget`
- Python ≥ 3.10，安装依赖：`pip install -r requirements.txt`

## 1. 配置核对

编辑 `config/build_config.yaml`：

- `workspace.root`：留空则**自动取本项目根目录**（`<project>/config/..`），做到通用、不依赖特定盘符；也可显式写绝对路径或相对路径。
- `workspace.work_dir`：所有中间产物根目录，留空默认 `<root>/.build-work`；支持绝对路径或相对 `root`。
- `workspace.rj_codex_bak`：可选，rj-codex 本地镜像快照，仅作离线参考（SKILL.md/资源）。若改用各阶段 `local_path` 指定本地仓库，则此项可留空。
- `git.*`：远程仓库拉取策略。
  - `shallow`：是否 `--depth=1` 浅克隆/浅拉取（默认 `true`，减少下载体积）。
  - `update_existing`：本地已存在克隆时是否仍 `fetch` 最新（默认 `true`；`false` 则复用本地、离线友好）。
  - `extra_clone_args` / `extra_fetch_args`：额外 git 参数，如 `["--filter=blob:none"]`。
- `codex_cli.repo` / `rj_codex.repo`：远程仓库地址（通用，可改为任意 fork/分支）。
- `codex_cli.local_path` / `rj_codex.local_path`：可选，指向**本地已克隆**的仓库目录；设置后跳过远程 clone/fetch，直接使用，适合离线或复用既有克隆。
- `proxy`：若公司网络需代理，设 `enabled: true` 并填 `http_proxy/https_proxy`，必要时填 `git_proxy/cargo_proxy`。
- `version_matrix`：每个 rj-codex 版本声明 `codex_cli.ref`（bs5189-web/codex 分支/tag）、`codex_desktop.version`、`rj_codex.ref`。
- `codex_cli.adaptations.default_steps`：该版本需要的适配补丁步骤。

### 运行时覆盖（CLI）

路径与本地仓库也可在命令行覆盖，无需改配置文件：

```powershell
# 自定义工作目录（绝对或相对项目根）
python -m acb.cli all --work-dir D:/build/rj-work

# 直接复用本地已克隆的源码目录，跳过远程拉取
python -m acb.cli all --local-codex-cli D:/src/codex --local-rj-codex D:/src/rj-codex
```

## 2. 环境自检

```powershell
python -m acb.cli verify-env
```

## 3. 先 dry-run 验证接线（不落盘、不编译）

```powershell
python -m acb.cli all --dry-run --no-skill-update
```

确认三阶段均 `OK`，再考虑真实构建。也可单独验证某个阶段：

```powershell
python -m acb.cli codex-cli --dry-run
python -m acb.cli codex-desktop --dry-run
python -m acb.cli rj-codex --dry-run
```

## 4. 真实构建

```powershell
# 全量（三阶段顺序，含 SKILL.md 自优化）
python -m acb.cli all

# 指定版本（需在 version_matrix 声明）
python -m acb.cli all --version 0.3.1442
```

阶段失败会自动按 `retry` 退避重试；关键阶段重试耗尽则中止并触发 SKILL.md 经验沉淀。

### 常见失败与处置

| 现象 | 可能原因 | 处置 |
| --- | --- | --- |
| `codex.exe` 编译失败 | LTO/并行/工具链 | 已默认关 LTO、并行 6；检查 `rustup` 工具链 |
| 网络超时/TLS 失败 | 代理未设 | 配置 `proxy.enabled=true` 及 cargo/git 代理 |
| `Get-AppxPackage` 找不到包 | 未安装 Codex Desktop | 先在微软商店安装 Codex Desktop |
| 商店 ACL 复制失败 | 权限 | 以管理员运行，或改用 `strategy: external` + `external_app_root` |
| 打包后启动无响应 | asar 入口应为 early-bootstrap.js | 见 SKILL.md 自动沉淀区块；检查 `windows-asar-overrides.mjs` |
| codex 版本错位 | 阶段一二版本不一致 | 对齐 `version_matrix` 中 codex-cli/desktop 版本 |

## 5. 手动维护 SKILL.md

```powershell
python -m acb.cli skill-update --version 0.3.1442
```

会把当前上下文（无实际错误）中的决策备注写回 SKILL.md；真正构建时的错误会由编排器自动写入。

## 6. 测试

```powershell
python -m unittest discover -s tests -p "test_*.py"
```

覆盖：配置解析、适配补丁幂等、SKILL.md 沉淀与幂等、CommandRunner 重试、全量 dry-run 连通、单阶段独立运行。
