"""Check the K1 archive and offline links. The 10 KB guideline is not a hard limit."""
import hashlib
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests/fixtures/load-plan"))
from links import check_links

ARCHIVE = ROOT / "docs/history/handoff-2026.md"
CURRENT = ROOT / "HANDOFF.md"


class Handoff(unittest.TestCase):
    def test_archive(self):
        notice = "2026-12-21 までの作業記録。現在の状態は HANDOFF.md を参照\n\n"
        self.assertTrue(ARCHIVE.is_file(), "missing K1 archive")
        text = ARCHIVE.read_text(encoding="utf-8")
        self.assertTrue(text.startswith(notice))
        # c079650:HANDOFF.md, ignoring inline destinations only.
        body = re.sub(r"\]\(([^)]*)\)", "]()", text[len(notice):])
        self.assertEqual(hashlib.sha256(body.encode()).hexdigest(),
                         "061edb38c6ef4252df5e2078f89432b11676927cc8c955c0a2ced1d154266941")

    def test_current_sections(self):
        text = CURRENT.read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"^## ", text, re.MULTILINE)), 5)
        for target in ("docs/history/handoff-2026.md", "tracking/cases.yaml", "evidence/README.md"):
            self.assertIn(f"]({target})", text)

    def test_links(self):
        for path in (CURRENT, ARCHIVE, ROOT / "README.md", ROOT / "docs/agent-workflow.md"):
            with self.subTest(path=path):
                check_links(ROOT, path)


if __name__ == "__main__":
    unittest.main()
