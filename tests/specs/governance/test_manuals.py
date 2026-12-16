"""Check the published source tree from the reader entry point."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


class ManualTests(unittest.TestCase):
    def test_document_routes_and_identities(self):
        pages = set((ROOT / "docs").rglob("*.md"))
        pending = [ROOT / "README.md"]
        visited = set()
        identifiers = set()
        while pending:
            path = pending.pop()
            if path in visited:
                continue
            visited.add(path)
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                candidate = (path.parent / link).resolve()
                if candidate in pages:
                    pending.append(candidate)
        self.assertFalse(pages - visited)
        for path in pages:
            meta = re.search(r"<!-- page-id: ([\w-]+) \| type: (\w+) \| audience: (.+?) \| summary: (.+?) -->", path.read_text())
            self.assertIsNotNone(meta, path)
            self.assertNotIn(meta[1], identifiers)
            identifiers.add(meta[1])

    def test_skill_identity_and_review_cases(self):
        import json
        skill = ROOT / ".agents/skills/radioprobe"
        header = (skill / "SKILL.md").read_text().split("---", 2)[1]
        self.assertIn("name: radioprobe", header)
        self.assertRegex(header, r"description: \S")
        cases = json.loads((skill / "evals.json").read_text())
        self.assertTrue(cases)
        requests = set()
        for case in cases:
            self.assertTrue(case["expected"].strip())
            self.assertTrue(case["request"].strip())
            self.assertNotIn(case["request"], requests)
            requests.add(case["request"])

    def test_local_manual_and_skill_links_resolve(self):
        pages = [ROOT / "README.md", ROOT / "AGENTS.md",
                 *ROOT.glob("docs/**/*.md"), *ROOT.glob(".agents/**/*.md")]
        for page in pages:
            for target in re.findall(r"\]\(([^)]+)\)", page.read_text()):
                if "://" not in target and not target.startswith("#"):
                    with self.subTest(page=page, target=target):
                        self.assertTrue((page.parent / target.split("#")[0]).exists())
