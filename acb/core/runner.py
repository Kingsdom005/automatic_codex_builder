"""子进程执行器：统一处理代理注入、超时、重试与 dry-run。"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from .exceptions import CommandError, TransientError
from .logging_utils import get_logger

logger = get_logger("acb.runner")


@dataclass
class RunResult:
    cmd: List[str]
    cwd: Optional[str]
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def combined(self) -> str:
        return f"$ {' '.join(self.cmd)}\n{self.stdout}\n{self.stderr}".strip()


class CommandRunner:
    """封装 subprocess，支持代理、超时、重试、dry-run。"""

    def __init__(
        self,
        proxy_env: Optional[Dict[str, str]] = None,
        timeout: float = 3600,
        dry_run: bool = False,
        logger_=None,
    ):
        self.proxy_env = proxy_env or {}
        self.timeout = timeout
        self.dry_run = dry_run
        self.log = logger_ or logger

    def _build_env(self, env_extra: Optional[Dict[str, str]]) -> Dict[str, str]:
        import os

        env = os.environ.copy()
        env.update(self.proxy_env)
        if env_extra:
            env.update({k: str(v) for k, v in env_extra.items()})
        return env

    def run(
        self,
        cmd: List[str],
        cwd: Optional[str] = None,
        env_extra: Optional[Dict[str, str]] = None,
        check: bool = True,
        retries: int = 0,
        retry_keywords: Optional[List[str]] = None,
    ) -> RunResult:
        """执行命令。retries>0 时对命中 transient 关键字的结果重试。"""
        retry_keywords = retry_keywords or []
        attempt = 0
        last: Optional[RunResult] = None

        while attempt <= retries:
            attempt += 1
            self.log.info(
                "执行命令 (第 %d/%d 次): %s%s",
                attempt,
                retries + 1,
                " ".join(cmd),
                f"  cwd={cwd}" if cwd else "",
            )
            if self.dry_run:
                self.log.info("[dry-run] 跳过实际执行：%s", " ".join(cmd))
                return RunResult(cmd, cwd, 0, "", "[dry-run] 未执行", False)

            try:
                proc = subprocess.run(
                    cmd,
                    cwd=cwd,
                    env=self._build_env(env_extra),
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
                last = RunResult(
                    cmd, cwd, proc.returncode, proc.stdout or "", proc.stderr or "", False
                )
            except subprocess.TimeoutExpired as exc:
                self.log.warning("命令超时 (%ss)：%s", self.timeout, " ".join(cmd))
                last = RunResult(cmd, cwd, -1, "", str(exc), True)
            except FileNotFoundError as exc:
                raise CommandError(f"命令不存在：{cmd[0]} —— {exc}")

            if last.ok:
                return last

            # 判断是否可重试
            is_transient = last.timed_out or any(
                kw.lower() in last.combined().lower() for kw in retry_keywords
            )
            if retries > 0 and attempt <= retries and is_transient:
                backoff = self._backoff(attempt)
                self.log.warning(
                    "命令失败且命中可重试条件，%ss 后重试：%s",
                    backoff,
                    last.stderr.strip().splitlines()[-1] if last.stderr else "",
                )
                time.sleep(backoff)
                continue

            if is_transient and retries > 0:
                raise TransientError(
                    f"命令重试 {retries} 次仍失败：{' '.join(cmd)}\n{last.stderr}"
                )
            if check:
                raise CommandError(
                    f"命令失败 (code={last.returncode})：{' '.join(cmd)}\n{last.stderr}",
                    returncode=last.returncode,
                    stderr=last.stderr,
                )
            return last

        # 理论上不会到这里
        assert last is not None
        return last

    @staticmethod
    def _backoff(attempt: int, base: float = 30.0, multiplier: float = 2.0) -> float:
        return base * (multiplier ** (attempt - 1))
