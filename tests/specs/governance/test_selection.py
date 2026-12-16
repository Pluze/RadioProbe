"""A missing owner must stop selection before executing other suites."""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from catalog import select, validate_catalog


class SelectionTests(unittest.TestCase):
    def test_wire_changes_reach_both_clients(self):
        plan = select(["docs/reference/serial-protocol.md"])
        for owner in ("host/python/", "host/matlab/", "hardware/"):
            self.assertTrue(any(name.startswith(owner) for name in plan))

    def test_manual_change_requires_no_device(self):
        plan = select(["docs/use/setup.md"])
        self.assertTrue(plan)
        self.assertTrue(all(name.startswith("governance/") for name in plan))

    def test_unknown_source_and_missing_evidence_fail(self):
        with self.assertRaises(ValueError):
            select(["new-platform/client.rs"])
        with TemporaryDirectory() as folder, self.assertRaises(ValueError):
            validate_catalog(Path(folder))

    def test_offline_plan_distinguishes_unexecuted_evidence(self):
        import json
        import subprocess
        import sys
        output = subprocess.check_output([sys.executable, "tests/verify.py", "--offline", "--plan"])
        plan = json.loads(output)
        self.assertTrue(any(item["environment"] == "connected" for item in plan))
        for item in plan:
            available = item["environment"] in {"native", "headless"}
            self.assertEqual(item["disposition"] == "selected", available)

    def test_invalid_profiles_fail_before_planning_or_execution(self):
        import subprocess
        import sys
        for mode in ([], ["--plan"]):
            for options in (["--port", ""], ["--port", "a'b"], ["--offline", "--port", "demo"]):
                with self.subTest(mode=mode, options=options):
                    result = subprocess.run(
                        [sys.executable, "tests/verify.py", *mode, *options],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("error:", result.stderr)

    def test_unknown_runner_cannot_disappear(self):
        from unittest.mock import patch
        from catalog import CONTRACTS
        with patch.dict(CONTRACTS, {"host/python/test_contract.py": ("transport","unknown")}):
            with self.assertRaisesRegex(ValueError,"environment"):
                validate_catalog()

    def test_move_and_cancelled_index_change_reach_both_hosts(self):
        import subprocess
        from unittest.mock import patch
        import catalog
        with TemporaryDirectory() as folder, patch.object(catalog, "ROOT", Path(folder)):
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                                "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                               cwd=root, check=True, capture_output=True)
            git("init")
            file = root/"host/python/old.py"
            file.parent.mkdir(parents=True)
            file.write_text("original")
            git("add",".")
            git("commit","-m","fixture")
            file.write_text("staged")
            git("add",".")
            file.write_text("original")
            self.assertIn("host/python/old.py", catalog.changes("HEAD"))
            new = root/"host/matlab/new.m"
            new.parent.mkdir()
            file.rename(new)
            paths = catalog.changes("HEAD")
            self.assertEqual(paths, ["host/matlab/new.m","host/python/old.py"])
            chosen = select(paths)
            self.assertIn("host/python/test_studio.py",chosen)
            self.assertIn("host/matlab/guiJourney.m", chosen)
            self.assertIn("hardware/device_contract.py",select(["host/matlab/new.m"]))

    def test_delivery_units_and_execution_profiles(self):
        from catalog import CONTRACTS
        for spec, env in {"hardware/test_image.py":"headless", "hardware/device_contract.py":"connected",
                          "hardware/repeated_jobs.py":"connected", "host/serialParity.m":"matlab",
                          "host/test_parity.py":"headless","host/python/test_studio.py":"headless",
                          "host/matlab/guiJourney.m":"connected-gui"}.items():
            self.assertEqual(CONTRACTS[spec][1],env)
