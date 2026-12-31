import sys
import unittest
from pathlib import Path
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "ai"))
from ai import cabinet_art, scene_plan

class Demo(unittest.TestCase):
    def test_missing(self):
        self.assertIsNone(scene_plan.plan({}, "예시"))

    def test_scale(self):
        self.assertEqual(cabinet_art.CABINET_SCALE, 1.7)

    def test_position(self):
        plan = scene_plan.plan({"locator":"1쪽", "title":"애자 확인"}, "관리번호 DEMO-00-01")
        self.assertEqual(plan["config"], "DEMO-00-01")
        self.assertEqual(plan["stand"], plan["auto_stand"])

    def test_assets(self):
        self.assertEqual(len(list((root / "ai/ai/prompts").glob("*.md"))), 10)
        self.assertTrue((root / "database/migrations/postgresql/014_scene_stands.sql").is_file())
