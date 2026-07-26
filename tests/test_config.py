"""配置加载测试：独立验证版本矩阵与代理/重试解析。"""

import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(REPO_ROOT, "config", "build_config.yaml")


class TestConfig(unittest.TestCase):
    def test_load(self):
        from acb.core.config import BuildConfig

        cfg = BuildConfig.load(CONFIG_PATH)
        self.assertTrue(cfg.version_matrix)
        self.assertIn("0.3.1442", cfg.version_matrix)
        m = cfg.mapping_for("0.3.1442")
        self.assertEqual(m.codex_cli_ref, "ruizhi-0.3.1442")
        self.assertEqual(m.rj_codex_ref, "main")

    def test_proxy_env(self):
        from acb.core.config import BuildConfig

        cfg = BuildConfig.load(CONFIG_PATH)
        cfg.proxy.enabled = True
        env = cfg.proxy.env()
        self.assertIn("HTTP_PROXY", env)
        self.assertIn("HTTPS_PROXY", env)
        cfg.proxy.enabled = False
        self.assertEqual(cfg.proxy.env(), {})


if __name__ == "__main__":
    unittest.main()
