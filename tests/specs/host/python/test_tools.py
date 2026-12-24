"""Web tools use the production driver and share Studio ownership."""
import unittest
from threading import Lock, Event
from types import SimpleNamespace
from unittest.mock import patch

from radioprobe.tools import measure


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.studio = SimpleNamespace(lock=Lock(), radio="", status="idle", port="test",
                                      monitor=SimpleNamespace(active=False), cancel_radio=Event())
        device = patch("radioprobe.tools.Device")
        self.addCleanup(device.stop)
        self.device = device.start()
        self.run_op = self.device.return_value.__enter__.return_value.run

    def test_validation_before_open(self):
        for request in [{"operation": "job.cancel"}, {"operation": "wifi.path"},
                        {"operation": "sensor.start", "extra": 1}, {"operation": "gatt.read"},
                        {"operation": "gatt.read", "tag": "invalid", "profile": "model"}]:
            with self.assertRaises(ValueError):
                measure(self.studio, request)
        self.device.assert_not_called()

    def test_exclusive_and_retry(self):
        self.studio.radio = "wifi.list"
        with self.assertRaisesRegex(ValueError, "busy"):
            measure(self.studio, {"operation": "system.info"})
        self.assertEqual(self.studio.radio, "wifi.list")
        self.device.assert_not_called()
        self.studio.radio = ""
        self.run_op.side_effect = [[{"capabilities": []}], RuntimeError("timeout"), [{"protocol": 1}]]
        for reason in ("Unsupported", "timeout"):
            with self.assertRaisesRegex(ValueError, reason):
                measure(self.studio, {"operation": "ble.scan"})
            self.assertEqual(self.studio.radio, "")
        self.assertEqual(measure(self.studio, {"operation": "system.info"})["frames"], [{"protocol": 1}])

    def test_explicit_tag_and_raw_bytes(self):
        self.run_op.side_effect = [[{"capabilities": ["gatt.read"]}],
                                   [{"type": "sample", "value_hex": "4142"}]]
        result = measure(self.studio, {"operation": "gatt.read", "tag": "0123456789ab", "profile": "model"})
        self.assertEqual(result["frames"][0], {"type": "sample", "value_hex": "4142", "value": "AB"})
        self.run_op.assert_called_with("gatt.read", stop_event=self.studio.cancel_radio,
                                       tag="0123456789ab", profile="model")
