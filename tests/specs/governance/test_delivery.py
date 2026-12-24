"""Prevent product version and license drift across independently built targets."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[3]


class DeliveryTests(unittest.TestCase):
    def test_product_version(self):
        metadata = (ROOT / "host/python/pyproject.toml").read_text()
        version, = re.findall(r'^version = "(\d+\.\d+(?:\.\d+)?)"$', metadata, re.M)
        sketch = (ROOT / "hardware/xiao-esp32c6/RadioProbe/RadioProbe.ino").read_text()
        self.assertIn(f'"firmware":"{version}"', sketch.replace(chr(92), ""))
        check = (ROOT / "tests/specs/hardware/device_contract.py").read_text()
        self.assertIn(f'info.get("firmware") != "{version}"', check)
        self.assertIn(f"**{version}**", (ROOT / "README.md").read_text())

    def test_license(self):
        self.assertEqual((ROOT / "LICENSE").read_bytes(), (ROOT / "host/python/LICENSE").read_bytes())
        self.assertIn('license = "MIT"', (ROOT / "host/python/pyproject.toml").read_text())


class FirmwareLayoutTests(unittest.TestCase):
    def test_sketch_implementations_are_in_modules(self):
        sketch = ROOT / "hardware/xiao-esp32c6/RadioProbe"
        self.assertEqual([p.name for p in sketch.glob("*.ino")], ["RadioProbe.ino"])
        for p in sketch.rglob("*"):
            if p.suffix in {".cpp", ".h", ".c", ".hpp"}:
                parts = p.relative_to(sketch).parts
                self.assertTrue(len(parts) >= 3 and parts[0] == "src",
                                f"Move {p.name} into src/<module>/")
        self.assertTrue((sketch / "src/core/RadioJobs.cpp").is_file())
