"""Synthetic checks for explicit survey, transport and pairing boundaries."""
from threading import Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from radioprobe import Device
from radioprobe.connectivity import classify, compare, experiment, network, recovered_runs


class Board:
    def __init__(self):
        self.boot = 1

    def run(self, op, **params):
        if op == "system.info":
            yield dict(capabilities=["wifi.check"], uptime_ms=2**32-100,
                       boot=self.boot, elf_sha256="test")
            return
        params["on_poll"]()
        for i in range(params["samples"]):
            yield dict(type="sample", t_ms=10+i, seq=i, channel=1, rssi_dbm=-60,
                       tcp1_ms=-1, tcp2_ms=-1, ssid_hex="4142")


class PathBoard(Board):
    def run(self, op, **params):
        if op == "system.info":
            info, = super().run(op, **params)
            yield dict(info, capabilities=["wifi.path"])
            return
        self.request = op, params.get("channel")
        for row in super().run(op, **params):
            yield dict(row, gateway_ms=[0, -1, None][row["seq"]], gateway_lead_ms=405)


class Connectivity(unittest.TestCase):
    def test_names(self):
        for raw in ("", "ff", "41"*32):
            row = network(dict(ssid_hex=raw, auth_mode=3, open=False))
            self.assertEqual(row["ssid_hex"], raw)
        for raw in ("00"*33, "41 ", None, "1", "ZZ"):
            with self.assertRaises(ValueError):
                network(dict(ssid_hex=raw, auth_mode=0, open=True))
        with self.assertRaises(ValueError):
            network(dict(ssid_hex="41", auth_mode=1, open=True))

    def test_shared_failure_requires_recovery_and_baseline(self):
        def runs(*outcomes, step=3):
            return recovered_runs([dict(seq=i, outcome=v, utc=f"2026-01-01T00:00:{step*i:02d}+00:00")
                                   for i, v in enumerate(outcomes)])
        failed = "both_failed"
        result, = runs("ok", failed, failed, "ok")
        self.assertEqual(result["rounds"], 2)
        self.assertEqual(result["recovery_utc"], "2026-01-01T00:00:09+00:00")
        self.assertFalse(runs("ok", failed))
        self.assertFalse(runs(failed, "ok"))
        self.assertFalse(runs("ok", failed, "ok", step=6))
        recovered, = runs("ok", failed, failed, "partial", "ok")
        self.assertEqual((recovered["rounds"], recovered["partial_edges"]), (2, 1))
        self.assertEqual(recovered["recovery_utc"], "2026-01-01T00:00:12+00:00")
        edges, = runs("ok", "partial", failed, "partial", "ok")
        self.assertEqual((edges["rounds"], edges["partial_edges"]), (1, 2))
        self.assertFalse(runs("ok", failed, "partial", "partial", "ok"))
        self.assertFalse(runs("ok", failed, "partial"))
        self.assertFalse(runs("partial", failed, "ok"))
        self.assertFalse(runs("ok", failed, "partial", failed, "ok"))
        for gap in ("probe_failed", "host_failed", "unpaired"):
            self.assertFalse(runs("ok", gap, failed, "ok"))
            self.assertFalse(runs("ok", failed, gap, "ok"))

    def test_outcomes(self):
        self.assertEqual(classify([1, 2], [-1, -1]), "host_failed")
        self.assertEqual(classify([-1, -1], [1, 2]), "probe_failed")
        self.assertEqual(classify([1, 2], [-1, 2]), "partial")
        self.assertEqual(classify([1, 2], [1, 2]), "ok")
        for raw, n in (("00", 1), ("41", True), ("", 1), ("41", 241)):
            with self.assertRaises(ValueError):
                list(compare(Board(), raw, n))

    @patch("radioprobe.connectivity.tcp", return_value=-1)
    def test_wrap_no_reuse_and_restart(self, tcp):
        rows = list(compare(Board(), "4142", 2))
        self.assertEqual(rows[-1]["counts"], {"both_failed": 1, "unpaired": 1})
        self.assertEqual(tcp.call_count, 2)
        self.assertNotIn("ssid", str(rows))
        board = Board()
        it = compare(board, "4142", 1)
        next(it)
        board.boot += 1
        with self.assertRaisesRegex(RuntimeError, "restarted"):
            list(it)

    @patch("radioprobe.connectivity.tcp", return_value=10)
    def test_gateway_opt_in_and_redaction(self, tcp):
        board = PathBoard()
        for value in (1, "yes", None):
            with self.assertRaises(ValueError):
                list(compare(board, "41", 1, gateway=value))
        for channel in (True, 0, 15, 1.5):
            with self.assertRaises(ValueError):
                list(compare(board, "41", 1, gateway=True, channel=channel))
        with self.assertRaisesRegex(ValueError, "lacks wifi.path"):
            list(compare(Board(), "41", 1, gateway=True))
        tcp.assert_not_called()
        rows = list(compare(board, "41", 3, gateway=True, channel=1))
        self.assertEqual(board.request, ("wifi.path", 1))
        self.assertEqual([r["gateway_ms"] for r in rows if r["kind"] == "round"], [0, -1, None])
        self.assertEqual(rows[-1]["gateway"], dict(reply=1, no_reply=1, unavailable=1))
        self.assertEqual(rows[-1]["counts"], dict(probe_failed=1, unpaired=2))
        self.assertNotIn("ssid", str(rows))
        self.assertNotIn("gateway", str(list(compare(Board(), "41", 1))))
        with self.assertRaisesRegex(ValueError, "Unexpected probe channel"):
            list(compare(board, "41", 1, gateway=True, channel=6))

    @patch("radioprobe.device.serial.Serial")
    def test_invalid_gateway_cancels(self, port):
        import json
        with Device("test") as board:
            for row in ({}, {"gateway_ms": False}, {"gateway_ms": -2},
                        {"gateway_ms": 4}, {"gateway_ms": 1, "gateway_lead_ms": -1}):
                request = board.next_id
                sample = dict(id=request, type="sample", seq=0, gateway_lead_ms=3)
                sample.update(row)
                port.return_value.read_until.side_effect = [
                    json.dumps(frame).encode() + b"\n" for frame in
                    (dict(id=request, type="accepted"), sample)]
                with self.assertRaisesRegex(ValueError, "gateway"):
                    list(board.run("wifi.path", ssid_hex="41", samples=1))
                cancel = json.loads(port.return_value.write.call_args[0][0])
                self.assertEqual((cancel["op"], cancel["job_id"]), ("job.cancel", request))

    def test_busy_and_recovery(self):
        studio = SimpleNamespace(lock=Lock(), radio="sdr", cancel_radio=Event(),
                                 monitor=SimpleNamespace(active=False), status="idle", port="test")
        with self.assertRaisesRegex(ValueError, "busy"):
            experiment(studio, "list", {})
        self.assertFalse(experiment(studio, "stop", {})["requested"])
        studio.radio = ""
        with patch("radioprobe.Device", side_effect=OSError("offline")), self.assertRaises(OSError):
            experiment(studio, "list", {})
        self.assertEqual(studio.radio, "")

    @patch("radioprobe.device.serial.Serial")
    def test_cancel_and_short_write(self, port):
        with Device("test") as board:
            stop = Event()
            stop.set()
            port.return_value.read_until.side_effect = [
                b'{"id":1,"type":"accepted"}\n', b'{"id":2,"type":"result"}\n',
                b'{"id":1,"type":"done","status":"cancelled"}\n']
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                list(board.run("wifi.list", stop_event=stop))
            self.assertIn(b"job.cancel", port.return_value.write.call_args[0][0])
            port.return_value.write.return_value = 0
            with self.assertRaises(OSError):
                board.send("system.info")
