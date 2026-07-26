"""SkillUpdaterAgent 测试：注入错误后把经验沉淀进 SKILL.md（不污染参考仓库）。"""

import os
import shutil
import tempfile
import unittest

from acb.agents.skill_updater import AUTO_END, AUTO_START, SkillUpdaterAgent
from acb.core.config import BuildConfig
from acb.core.context import BuildContext

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(REPO_ROOT, "config", "build_config.yaml")
SRC_SKILL = os.path.join(
    REPO_ROOT, "..", "rj-codex-bak", "docs", "build", "skills",
    "rj-codex-windows", "SKILL.md",
)


class TestSkillUpdater(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        # 把真实 SKILL.md 复制到临时仓库，避免改动参考快照
        dst_dir = os.path.join(
            self.tmp, "docs", "build", "skills", "rj-codex-windows"
        )
        os.makedirs(dst_dir, exist_ok=True)
        self.skill_dst = os.path.join(dst_dir, "SKILL.md")
        if os.path.exists(SRC_SKILL):
            shutil.copyfile(SRC_SKILL, self.skill_dst)
        else:
            with open(self.skill_dst, "w", encoding="utf-8") as fh:
                fh.write("# 原始 SKILL\n")

        self.cfg = BuildConfig.load(CONFIG_PATH)
        self.cfg.rj_codex_bak = self.tmp
        self.ctx = BuildContext(
            config=self.cfg,
            version="0.3.1442",
            mapping=self.cfg.mapping_for("0.3.1442"),
            dry_run=False,
        )
        self.ctx.record_error(
            "rj-codex",
            "打包后启动无响应：package.json main 指向 .vite/build/bootstrap.js 不存在",
        )
        self.ctx.record_error(
            "codex-cli", "cargo error: could not compile codex-cli（链接失败）"
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_update_writes_section_and_matches(self):
        res = SkillUpdaterAgent().update(self.ctx, success=False)
        self.assertTrue(res.section_added)
        with open(res.skill_md, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn(AUTO_START, content)
        self.assertIn(AUTO_END, content)
        # 命中“启动无响应/早期入口”与“cargo 编译”两条经验
        self.assertIn("early-bootstrap", content)
        self.assertIn("cargo 编译 codex-cli 失败", content)
        # 原始标题保留
        self.assertIn("原始 SKILL", content) if not os.path.exists(
            SRC_SKILL
        ) else None

    def test_update_is_idempotent(self):
        SkillUpdaterAgent().update(self.ctx, success=False)
        with open(self.skill_dst, "r", encoding="utf-8") as fh:
            first = fh.read()
        # 再次更新应就地替换而非堆叠
        SkillUpdaterAgent().update(self.ctx, success=False)
        with open(self.skill_dst, "r", encoding="utf-8") as fh:
            second = fh.read()
        self.assertEqual(first.count(AUTO_START), 1)
        self.assertEqual(second.count(AUTO_START), 1)


if __name__ == "__main__":
    unittest.main()
