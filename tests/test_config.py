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

    def test_generic_paths(self):
        """工作目录默认相对项目根解析，且支持运行时覆盖（通用、不依赖盘符）。"""
        from acb.core.config import BuildConfig

        cfg = BuildConfig.load(CONFIG_PATH)
        # root 留空 -> 自动推断为项目根
        self.assertEqual(cfg.project_root, REPO_ROOT)
        # work_dir 默认相对 root 解析为绝对路径
        self.assertTrue(os.path.isabs(cfg.work_dir))
        self.assertTrue(cfg.work_dir.endswith(os.path.join(".build-work")))

        # 绝对路径覆盖
        cfg.set_work_dir("D:/tmp/rj")
        self.assertEqual(os.path.normpath(cfg.work_dir), os.path.normpath("D:/tmp/rj"))
        # 相对路径覆盖（相对 project_root）
        cfg.set_work_dir("mywork")
        self.assertEqual(
            os.path.normpath(cfg.work_dir), os.path.normpath(os.path.join(REPO_ROOT, "mywork"))
        )

    def test_git_and_local_path(self):
        """git 策略与本地仓库路径默认解析正确。"""
        from acb.core.config import BuildConfig

        cfg = BuildConfig.load(CONFIG_PATH)
        self.assertTrue(cfg.git.shallow)
        self.assertTrue(cfg.git.update_existing)
        # 未配置 local_path 时为空
        self.assertEqual(cfg.codex_cli.local_path, "")
        self.assertEqual(cfg.rj_codex.local_path, "")
        # resolve_path 对空串返回空（避免把空路径拼到根目录）
        self.assertEqual(cfg.resolve_path(""), "")
        # 相对 local_path 经 CLI 覆盖后被解析为绝对路径
        cfg.set_local_path("codex-cli", "D:/src/codex")
        self.assertEqual(
            os.path.normpath(cfg.codex_cli.local_path), os.path.normpath("D:/src/codex")
        )


if __name__ == "__main__":
    unittest.main()
