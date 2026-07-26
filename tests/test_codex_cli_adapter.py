"""codex-cli 适配补丁库测试：验证补丁可落地且幂等。"""

import os
import shutil
import tempfile
import unittest

from acb.modules.adapters import AdapterContext, run_steps

# 模拟 build-windows.mjs 中的原始 home-dir 片段
HOME_LIB_ORIGINAL = '''pub fn find_codex_home() -> PathBuf {
    let codex_home_env = std::env::var("CODEX_HOME")
        .ok()
        .filter(|val| !val.is_empty());
    find_codex_home_from_env(codex_home_env.as_deref())
}
'''


class TestAdapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "codex")
        home_dir = os.path.join(
            self.repo, "codex-rs", "utils", "home-dir", "src"
        )
        os.makedirs(home_dir, exist_ok=True)
        with open(os.path.join(home_dir, "lib.rs"), "w", encoding="utf-8") as fh:
            fh.write(HOME_LIB_ORIGINAL)
        self.ctx = AdapterContext(
            repo_root=self.repo,
            rj_codex_bak=self.tmp,
            codex_cli_version="0.3.1442",
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _home_content(self):
        p = os.path.join(
            self.repo, "codex-rs", "utils", "home-dir", "src", "lib.rs"
        )
        with open(p, "r", encoding="utf-8") as fh:
            return fh.read()

    def test_home_patch_applied_and_idempotent(self):
        run_steps(["home_ruizhi_env"], self.ctx)
        once = self._home_content()
        self.assertIn("RUIZHI_HOME", once)
        self.assertEqual(once.count("RUIZHI_HOME"), 1)

        # 再次应用应跳过（不重复注入）
        run_steps(["home_ruizhi_env"], self.ctx)
        self.assertEqual(self._home_content().count("RUIZHI_HOME"), 1)


if __name__ == "__main__":
    unittest.main()
