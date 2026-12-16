"""Exercise the real recorder boundary with only synthetic serial inputs."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from radioprobe.studio import ASSETS, Studio


class RecordingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.studio = Studio("synthetic", self.folder)

    def test_older_recording_survives_short_write_and_page_boundary(self):
        name = "1"*8 + "T" + "2"*12 + "Z"
        path = self.folder / (name + ".jsonl")
        path.write_bytes(b'{"kind":"health","ms":1}\n'*1024 + b'{"kind":"en')
        rows, pos, more = self.studio.read(name, 0)
        self.assertTrue(more)
        self.assertEqual(len(rows), 1024)
        self.assertEqual(self.studio.read(name, pos), ([], pos, False))
        with path.open("ab") as file:
            file.write(b'd","status":"complete"}\n')
        reopened = Studio("synthetic", self.folder)
        rows, end, more = reopened.read(name, pos)
        self.assertEqual(rows, [{"kind":"end", "status":"complete"}])
        self.assertEqual(end, path.stat().st_size)
        self.assertFalse(more)
        with self.assertRaisesRegex(ValueError, "truncated"):
            reopened.read(name, end+1)

    def test_start_failure_retry_and_next_job(self):
        s = self.studio
        with patch("radioprobe.recording.Thread.start", side_effect=RuntimeError("no worker")):
            with self.assertRaisesRegex(ValueError, "worker"):
                s.start(["ble.trend"])
        self.assertEqual((s.status,s.current,s.files()), ("error","",[]))
        info = dict(boot=123,elf_sha256="test",capabilities=["ble.trend"])
        workers = []

        def launch(**kwargs):
            workers.append(Thread(**kwargs))
            return workers[-1]

        def record(mode):
            name = s.start([mode])
            workers[-1].join(timeout=4)
            self.assertFalse(workers[-1].is_alive())
            return name

        with patch("radioprobe.recording.Thread",launch), patch("radioprobe.recording.Device") as factory:
            device = factory.return_value.__enter__.return_value
            device.run.side_effect = [[info], TimeoutError("fixture timeout"), [info],
                                      [{"type":"accepted"},{"type":"done","status":"complete","dropped":0}],
                                      [info], [info], [info]]
            failed = record("ble.trend")
            self.assertEqual(s.status, "error")
            original = (self.folder/(failed+".jsonl")).read_bytes()
            retry = record("ble.trend")
            self.assertEqual(s.status, "complete")
            rows, _, _ = s.read(retry, 0)
            self.assertEqual([r["kind"] for r in rows], ["plan","health","job","ble","done","health","end"])
            self.assertEqual(rows[3]["rows"], [])
            self.assertEqual(rows[-1]["status"], "complete")
            with self.assertRaisesRegex(ValueError, "changed"):
                s.request_stop(failed)
            self.assertFalse(s.stop.is_set())
            final = record("system.info")
            self.assertEqual(s.read(final,0)[0][-1]["status"], "complete")
            self.assertEqual(factory.return_value.__exit__.call_count, 3)
            self.assertEqual((self.folder/(failed+".jsonl")).read_bytes(),original)
            self.assertEqual(json.loads(original.splitlines()[-1])["status"],"error")

    def test_dashboard_assets_are_present(self):
        for name in ("studio.html","studio.js","studio.css"):
            self.assertGreater((ASSETS/name).stat().st_size,0)
