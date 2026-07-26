"""全量连通（dry-run）测试：验证三阶段接线与独立运行。"""

import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(REPO_ROOT, "config", "build_config.yaml")


class TestIntegrationDryRun(unittest.TestCase):
    def test_full_pipeline_dry_run(self):
        from acb.agents.orchestrator import BuildOrchestrator
        from acb.core.config import BuildConfig

        cfg = BuildConfig.load(CONFIG_PATH)
        orch = BuildOrchestrator(cfg, dry_run=True)
        ok = orch.run(version="0.3.1442", stages=None, update_skill=False)
        self.assertTrue(ok)

    def test_single_stage_independent_dry_run(self):
        from acb.agents.orchestrator import BuildOrchestrator
        from acb.core.config import BuildConfig

        cfg = BuildConfig.load(CONFIG_PATH)
        orch = BuildOrchestrator(cfg, dry_run=True)
        # 独立运行 rj-codex 阶段（无上游产物）也应能通过接线校验
        ok = orch.run(version="0.3.1442", stages=["rj-codex"], update_skill=False)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
