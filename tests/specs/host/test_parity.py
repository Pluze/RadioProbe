"""Check native session outcomes against a shared, synthetic wire transcript."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from radioprobe import Device


class ParityTests(unittest.TestCase):
    def test_ordered_exchange_and_recovery(self):
        frames = json.loads(Path(__file__).with_name("frames.json").read_text())
        with patch("radioprobe.device.serial.Serial") as port, Device("test") as board:
            port.return_value.read_until.side_effect = [
                json.dumps(frame).encode() + b"\n" for frame in frames
            ]
            sample = list(board.run("wifi.scan"))[1]
            self.assertEqual((sample["channel"], sample["rssi_dbm"], sample["t_ms"]), (6, -53, 420))
            for operation, reason in [("ble.observe", "cancelled"), ("system.info", "protocol"), ("wifi.scan", "busy")]:
                with self.assertRaisesRegex(RuntimeError, reason):
                    list(board.run(operation))
            self.assertEqual(list(board.run("system.info"))[0]["protocol"], 1)
            raw = list(board.run("ble.raw"))
            self.assertEqual(raw[1]["rsp_hex"], "03084142")
            self.assertEqual(raw[-1]["dropped"], 0)
            energy = list(board.run("rf.energy"))[1]
            self.assertEqual(energy["power_dbm"], list(range(-100, -84)))
            self.assertEqual(energy["dwell_us"], 2048)
            self.assertEqual(list(board.run("ble.ext"))[1]["secondary_phy"], 2)
            self.assertEqual(list(board.run("wifi.csi"))[1]["rms"], list(range(1, 9)))
            model = list(board.run("gatt.read", tag="112233445566", profile="model"))[1]
            self.assertEqual(bytes.fromhex(model["value_hex"]), b"AB")
            watch = list(board.run("rf.watch"))[1]
            self.assertEqual((watch["center_mhz"],watch["hits"]), (2430,4))
            self.assertEqual(list(board.run("wifi.activity"))[1]["frames"], 12)
            self.assertEqual(list(board.run("wpan.frames"))[1]["mean_lqi"], 165.5)
            self.assertEqual(list(board.run("ble.trend"))[1]["peaks_dbm"][:2], [-67, None])

            for reason in ["order","order","order","sequence"]:
                with self.assertRaisesRegex(RuntimeError, reason):
                    list(board.run("wifi.scan"))
            with self.assertRaisesRegex(RuntimeError, "Incomplete"):
                list(board.run("wifi.csi"))
            self.assertEqual(list(board.run("wifi.scan"))[-1]["status"], "complete")
            self.assertEqual(list(board.run("system.info"))[0]["protocol"], 1)

            params = dict(ssid_hex="4c6162", samples=1)
            link = list(board.run("wifi.check", **params))[1]
            self.assertEqual((link["tcp1_ms"], link["tcp2_ms"]), (-1, 25))
            with self.assertRaisesRegex(RuntimeError, "Incomplete"):
                list(board.run("wifi.check", **params))
            self.assertEqual(list(board.run("system.info"))[0]["protocol"], 1)

            named = list(board.run("wifi.list"))[1]
            self.assertEqual(named["ssid"], 'Lab\n"')
            self.assertTrue(named["open"])
            with self.assertRaisesRegex(RuntimeError, "Incomplete"):
                list(board.run("wifi.sense"))
            self.assertEqual(list(board.run("system.info"))[0]["protocol"], 1)

            params.update(samples=3, channel=1)
            path = list(board.run("wifi.path", **params))[1:-1]
            self.assertEqual([r["gateway_ms"] for r in path], [0, -1, None])
            self.assertEqual(path[1]["t_ms"] - path[1]["gateway_lead_ms"], 12000)
            with self.assertRaisesRegex(RuntimeError, "Incomplete"):
                list(board.run("wifi.path", **params))
            info, = board.run("system.info")
            self.assertEqual((info["protocol"], info["largest_block_bytes"]), (1, 32768))

    def test_energy_change(self):
        from radioprobe.monitor import compare, fingerprint
        rows = [dict(type="sample", seq=i, t_ms=i*90, first_channel=11, dwell_us=2048,
                     power_dbm=[-95]*16) for i in range(32)]
        frames = [dict(type="accepted"), *rows, dict(type="done", status="complete")]
        base = fingerprint(frames)
        for i,row in enumerate(rows):
            row["power_dbm"][0] = -85
            row["power_dbm"][1] = -86
            if i < 8:
                row["power_dbm"][15] = -75
        self.assertEqual(compare(base, fingerprint(frames))["changed_channels"], [11,26])
        with self.assertRaises(ValueError):
            fingerprint(frames[:-1])
