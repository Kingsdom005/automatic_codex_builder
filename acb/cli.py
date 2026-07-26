"""命令行入口：独立运行各阶段 / 全量连通构建 / 环境校验。

示例：
  python -m acb.cli verify-env
  python -m acb.cli codex-cli --version 0.3.1442 --dry-run
  python -m acb.cli codex-desktop --strategy external --external-app-root "C:/.../Codex"
  python -m acb.cli rj-codex --dry-run
  python -m acb.cli all --dry-run            # 全量连通验证
  python -m acb.cli all                       # 真实全量构建（会触发商店/编译/打包）
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys

from . import modules  # noqa: F401  触发 @register 装饰器注册各阶段
from .core.config import BuildConfig
from .core.logging_utils import get_logger, setup_logging
from .core.registry import all_modules

log = get_logger("acb.cli")


def _default_config_path() -> str:
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(repo_root, "config", "build_config.yaml")


def _load_config(path: str) -> BuildConfig:
    if not os.path.exists(path):
        print(f"配置文件不存在：{path}", file=sys.stderr)
        sys.exit(2)
    return BuildConfig.load(path)


def _verify_env() -> int:
    tools = ["git", "cargo", "rustup", "node", "npm", "powershell", "winget"]
    print("环境工具检测：")
    ok = True
    for t in tools:
        present = bool(shutil.which(t))
        ok = ok and present
        print(f"  [{'OK' if present else 'MISSING'}] {t}")
    print("平台：", sys.platform)
    return 0 if ok else 1


def cmd_verify_env(_args, _cfg: BuildConfig) -> int:
    return _verify_env()


def cmd_stage(args, cfg: BuildConfig) -> int:
    from .agents.orchestrator import BuildOrchestrator

    orch = BuildOrchestrator(cfg, dry_run=args.dry_run)
    version = args.version or cfg.default_version
    stages = [args.stage] if args.stage else None
    ok = orch.run(version=version, stages=stages, update_skill=not args.no_skill_update)
    return 0 if ok else 1


def cmd_all(args, cfg: BuildConfig) -> int:
    from .agents.orchestrator import BuildOrchestrator

    orch = BuildOrchestrator(cfg, dry_run=args.dry_run)
    ok = orch.run(
        version=args.version or cfg.default_version,
        stages=None,
        update_skill=not args.no_skill_update,
    )
    return 0 if ok else 1


def cmd_skill_update(args, cfg: BuildConfig) -> int:
    from .agents.orchestrator import BuildOrchestrator
    from .agents.skill_updater import SkillUpdaterAgent
    from .core.context import BuildContext

    orch = BuildOrchestrator(cfg, dry_run=args.dry_run)
    ctx = orch._make_context(args.version or cfg.default_version)
    ctx.record_log("手动触发 SKILL.md 经验沉淀（无实际构建）。")
    res = SkillUpdaterAgent().update(ctx, success=True)
    print(f"SKILL.md: {res.skill_md}  命中经验: {len(res.matched_ids)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="acb", description="自动化构建锐捷 rj-codex 的多智能体工作流"
    )
    # 共享参数放到 parent，确保出现在子命令之后也能解析
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument("--config", default=_default_config_path(), help="配置文件路径")
    parent.add_argument("--log-file", default=None, help="日志文件（可选）")
    parent.add_argument(
        "--dry-run", action="store_true", help="只验证逻辑与接线，不落地副作用"
    )
    parent.add_argument(
        "--work-dir", default=None, help="覆盖工作目录（绝对路径或相对项目根）"
    )
    parent.add_argument(
        "--local-codex-cli",
        default=None,
        help="指向本地已克隆的 codex 仓库目录，跳过远程拉取",
    )
    parent.add_argument(
        "--local-rj-codex",
        default=None,
        help="指向本地已克隆的 rj-codex 仓库目录，跳过远程拉取",
    )

    sub = p.add_subparsers(dest="command")

    sub.add_parser(
        "verify-env", parents=[parent], help="检测构建所需工具链"
    ).set_defaults(func=cmd_verify_env)

    for stage in ("codex-cli", "codex-desktop", "rj-codex"):
        sp = sub.add_parser(stage, parents=[parent], help=f"独立运行阶段：{stage}")
        sp.set_defaults(func=cmd_stage, stage=stage)
        sp.add_argument(
            "--version", default=None, help="rj-codex 版本（查 version_matrix）"
        )
        sp.add_argument(
            "--no-skill-update", action="store_true", help="跳过 SKILL.md 更新"
        )

    allp = sub.add_parser("all", parents=[parent], help="全量连通构建（三阶段顺序执行）")
    allp.set_defaults(func=cmd_all)
    allp.add_argument("--version", default=None, help="rj-codex 版本")
    allp.add_argument(
        "--no-skill-update", action="store_true", help="跳过 SKILL.md 更新"
    )

    skp = sub.add_parser(
        "skill-update", parents=[parent], help="仅触发 SKILL.md 经验沉淀"
    )
    skp.set_defaults(func=cmd_skill_update)
    skp.add_argument("--version", default=None, help="rj-codex 版本")

    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    setup_logging(log_file=args.log_file)
    if args.command == "verify-env":
        return args.func(args, None)

    cfg = _load_config(args.config)
    # 运行时覆盖（通用：路径与本地仓库均可由 CLI 指定，覆盖配置文件）
    cfg.set_work_dir(getattr(args, "work_dir", None))
    cfg.set_local_path("codex-cli", getattr(args, "local_codex_cli", None))
    cfg.set_local_path("rj-codex", getattr(args, "local_rj_codex", None))
    log.info("配置摘要：\n  " + "\n  ".join(cfg.summary_lines()))
    # 把 dry-run 透传给配置无关执行器
    return args.func(args, cfg)


if __name__ == "__main__":
    raise SystemExit(main())
