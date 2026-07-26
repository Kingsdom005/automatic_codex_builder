"""CommandRunner 测试：验证 dry-run 与瞬时错误重试逻辑。"""

import subprocess
import unittest
from unittest import mock

from acb.core.exceptions import TransientError
from acb.core.runner import CommandRunner


class TestCommandRunner(unittest.TestCase):
    def test_dry_run_returns_ok_without_exec(self):
        runner = CommandRunner(dry_run=True)
        res = runner.run(["git", "clone", "https://example.com/x"], retries=2)
        self.assertTrue(res.ok)
        self.assertIn("[dry-run]", res.stderr)

    def test_retry_on_transient_then_success(self):
        runner = CommandRunner(timeout=5)
        # 第一次超时（timed out），第二次成功
        calls = []

        def fake_run(cmd, cwd=None, env=None, capture_output=False, text=False,
                     timeout=None):
            calls.append(1)
            if len(calls) == 1:
                return subprocess.CompletedProcess(
                    cmd, -1, "", "network is timed out"
                )
            return subprocess.CompletedProcess(cmd, 0, "ok", "")

        with mock.patch("subprocess.run", fake_run), mock.patch("time.sleep"):
            res = runner.run(["cargo", "build"], retries=2, retry_keywords=["timed out"])
        self.assertTrue(res.ok)
        self.assertEqual(len(calls), 2)

    def test_retry_exhausted_raises_transient(self):
        runner = CommandRunner(timeout=5)
        calls = []

        def fake_run(cmd, cwd=None, env=None, capture_output=False, text=False,
                     timeout=None):
            calls.append(1)
            return subprocess.CompletedProcess(cmd, -1, "", "connection timed out")

        with mock.patch("subprocess.run", fake_run), mock.patch("time.sleep"):
            with self.assertRaises(TransientError):
                runner.run(
                    ["cargo", "build"], retries=2, retry_keywords=["timed out"]
                )
        self.assertEqual(len(calls), 3)  # 初始 + 2 次重试


if __name__ == "__main__":
    unittest.main()
