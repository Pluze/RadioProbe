"""Synthetic passive observations. No physical port or caller database."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from radioprobe.presence import History
from radioprobe.studio import Studio, ASSETS


class PresenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.studio = Studio("synthetic", Path(folder.name))
        self.m = self.studio.monitor
        self.db = self.m.history
        self.t = int(time.time())-180
        self.row = dict(tag="abcdef012345", peaks_dbm=[-80, None, -50, -60, None, None, None, None])

    def test_stability_does_not_bridge_absence(self):
        with self.db.db() as db:
            db.executemany("INSERT INTO levels VALUES(?,?,?,1)",
                           [("test",1,-80),("test",2,-77),("test",30,-40)])
        self.assertEqual(self.db.snapshot("test")["stability"],
                         dict(adjacent_minutes=1,median_step_db=3))
        self.assertIsNone(self.db.snapshot()["stability"]["median_step_db"])

    def test_hourly_sampling_excludes_old_scans_and_preserves_gaps(self):
        self.db.scan(self.t-4000, 1, [])
        for seconds, lossy in [(0, 0), (10, 3), (60, 0), (95, 0), (167, 1)]:
            self.db.scan(self.t+seconds, 1, [], dropped=lossy)
        for dropped in (-1, True, 2.5):
            with self.assertRaises(ValueError):
                self.db.scan(self.t+170, 1, [], dropped=dropped)
        self.assertEqual(self.db.snapshot()["sampling"], dict(scans=5, partial=2, gaps=2, longest_gap_s=72))
        self.db.clear()
        self.assertEqual(self.db.snapshot()["sampling"], dict(scans=0, partial=0, gaps=0, longest_gap_s=None))

    def test_lost_return_pause_and_identity(self):
        self.db.scan(self.t, 1, [self.row], wifi=[dict(channel=6, rssi_dbm=-68),
                                                dict(channel=6, rssi_dbm=-62)])
        data = self.db.snapshot()
        s, = data["live"]
        self.assertEqual((s["level"], s["seconds"], s["visits"]), (-60, 3, 1))
        self.assertEqual(data["wifi"], [dict(channel=6, count=2, peak=-62)])
        self.assertNotIn(self.row["tag"], str(data))
        key = s["id"]
        self.db.edit(key, "Test receiver", -52)
        for offset in (9,18,27):
            self.db.scan(self.t+offset, 1, [], dropped=int(offset==18))
        self.assertEqual(self.db.snapshot()["live"][0]["state"], "fading")
        self.db.scan(self.t+36, 1, [])
        self.assertFalse(self.db.snapshot()["live"])
        self.db.scan(self.t+45, 1, [self.row])
        self.db.pause()
        self.db.scan(self.t+54, 1, [self.row])
        snap = self.db.snapshot(key, query="receiver")
        self.assertEqual([e["kind"] for e in snap["changes"]], ["resume","return","lost","first"])
        signal, = snap["history"]
        self.assertEqual((signal["visits"], signal["seconds"], signal["reference"]), (2, 9, -52))
        other = History(self.db.path)
        self.assertFalse(other.snapshot()["live"])
        other.scan(self.t+63, 2, [self.row])
        item, = other.snapshot()["live"]
        self.assertNotEqual(item["id"], key)
        self.assertEqual(item["label"], "")
        self.assertEqual(other.snapshot(key)["selected"][0]["label"], "Test receiver")
        self.m.control("clear")
        for field in ("history","events","levels","wifi","recent"):
            self.assertEqual(other.snapshot(key)[field], [])

    def test_invalid_frames_gap_and_retention(self):
        self.db.scan(self.t, 1, [self.row])
        key = self.db.snapshot()["live"][0]["id"]
        with self.assertRaises(ValueError):
            self.db.scan(self.t+9, 1, [self.row,self.row])
        with self.assertRaises(ValueError):
            self.db.edit(key,"bad",-400)
        self.db.scan(self.t+60, 1, [])
        self.assertEqual(self.db.snapshot(key)["selected"][0]["state"],"paused")
        self.db.scan(self.t+8*86400, 1, [])
        snap = self.db.snapshot(key)
        self.assertFalse(snap["events"] or snap["history"] or snap["levels"])

    def test_ownership_and_worker_rollback(self):
        self.m.active = True
        with self.assertRaises(ValueError):
            self.studio.start(["ble.trend"])
        with self.assertRaises(ValueError):
            self.m.control("clear")
        with self.assertRaises(ValueError):
            self.m.control("stop", "stale")
        self.assertFalse(self.m.stop.is_set())
        self.m.active = False
        self.studio.status = "running"
        with self.assertRaises(ValueError):
            self.m.control("start")
        self.studio.status = "idle"
        with patch("radioprobe.presence.Thread.start", side_effect=RuntimeError):
            with self.assertRaises(ValueError):
                self.m.control("start")
        self.assertFalse(self.m.active)

    def test_retry_same_boot_and_reject_replacement(self):
        info = dict(boot=1,elf_sha256="demo",capabilities=["ble.trend"])
        frames = [{"type":"accepted"},self.row,{"type":"done","status":"complete","dropped":0}]
        with patch("radioprobe.presence.Device") as device, patch.object(self.m.stop,"wait") as wait:
            device.return_value.__enter__.return_value.run.side_effect = [
                [info], TimeoutError("test"), [info], frames, [info], frames, [dict(info,boot=2)]]
            self.m.run()
            self.assertEqual(device.call_count,2)
            self.assertEqual(wait.call_args_list[0].args,(5,))
            self.assertEqual(device.return_value.__exit__.call_count,2)
        self.assertIn("identity changed", self.m.error)
        self.assertFalse(self.m.active)
        snap = self.m.snapshot()
        self.assertEqual(snap["history"][0]["hits"],1)
        self.assertEqual(snap["history"][0]["state"],"paused")
        for ext in ("html","css","js"):
            self.assertTrue((ASSETS/("radar."+ext)).is_file())
