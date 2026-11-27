import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SKILLS_ROOT = REPO_ROOT / ".agents" / "skills"
SKILL_NAMES = (
    "openusim-welcome",
    "openusim-plan-experiment",
    "openusim-run-experiment",
    "openusim-analyze-results",
    "openusim-capture-insights",
)


class OpenUSimStageSkillDocsTest(unittest.TestCase):
    def test_stage_skill_bundle_exists(self):
        for name in SKILL_NAMES:
            entry = SKILLS_ROOT / name / "SKILL.md"
            with self.subTest(skill=name):
                self.assertTrue(entry.is_file(), msg=entry)

    def test_claude_skill_symlinks_cover_repo_local_stage_skills(self):
        for name in SKILL_NAMES:
            alias = REPO_ROOT / ".claude" / "skills" / name
            with self.subTest(skill=name):
                self.assertTrue(alias.is_symlink(), msg=alias)
                self.assertTrue((alias / "SKILL.md").is_file(), msg=alias)
                self.assertEqual(alias.resolve(), (SKILLS_ROOT / name).resolve())

    def test_reference_cards_expose_reference_hint_block(self):
        for card in sorted((SKILLS_ROOT / "openusim-references").glob("*.md")):
            with self.subTest(card=card.name):
                text = card.read_text(encoding="utf-8")
                hints = re.findall(r"<reference-hint>(.*?)</reference-hint>", text, re.S)
                self.assertEqual(len(hints), 1, "expected one reference hint")
                for field in ("use-when", "focus", "keywords"):
                    match = re.search(rf"<{field}>(.*?)</{field}>", hints[0], re.S)
                    self.assertIsNotNone(match, msg=f"missing <{field}>")
                    self.assertTrue(match.group(1).strip(), msg=f"empty <{field}>")
