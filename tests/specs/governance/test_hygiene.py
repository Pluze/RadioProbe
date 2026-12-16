"""Scan source and guidance, including untracked files, for checkout leaks."""
import os
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[3]
EXCLUDED = {".git", ".venv", "artifacts", "__pycache__", "node_modules"}
TEXT = {".ino", ".cpp", ".h", ".py", ".m", ".md", ".json", ".toml", ".yml",
        ".yaml", ".sh", ".txt", ".tsv", ".csv", ".xml", ".html", ".js", ".css", ".command", ".swift", ".plist"}


class HygieneTests(unittest.TestCase):
    def test_source_text(self):
        issues = []
        for folder, dirs, files in os.walk(ROOT, followlinks=False):
            dirs[:] = [d for d in dirs if d not in EXCLUDED and not d.endswith(".egg-info")
                       and Path(folder, d) != ROOT / "local/backups"]
            for name in files:
                path = Path(folder, name)
                if path.suffix not in TEXT and name not in {".gitignore", ".gitattributes", "LICENSE", "NOTICE"}:
                    continue
                for number, line in enumerate(path.read_text().splitlines(), 1):
                    if any(c.isalpha() and not c.isascii() and
                           not (0x391 <= ord(c) <= 0x3ff or 0x2070 <= ord(c) <= 0x214f or c in "Åå")
                           for c in line):
                        issues.append((path.relative_to(ROOT), number, "non-English text"))
                    if re.search(r"/(?:Users|home)/[^/\s]+|(?<![A-Za-z])[A-Za-z]:[\\/]", line):
                        issues.append((path.relative_to(ROOT), number, "machine path"))
                    if re.search(r"\d{8}_\d{6}", line):
                        issues.append((path.relative_to(ROOT), number, "timestamp token"))
                    if path.suffix == ".m":
                        symbol = re.match(r"\s*function\s+(?:(?:\[[^]]+\]|\w+)\s*=\s*)?(\w+)", line)
                        if symbol and len(symbol[1]) > 63:
                            issues.append((path.relative_to(ROOT), number, "identifier length"))
                        if re.search(r"(?<![\w.])(?:eval|evalin|feval|assignin|str2func|parpool|system|unix)\s*\(|\bparfor\s|%#ok", line):
                            issues.append((path.relative_to(ROOT), number, "runtime boundary"))
        self.assertFalse(issues, issues)
