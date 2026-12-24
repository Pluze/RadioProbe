"""Synthetic checks for explicit survey, transport and pairing boundaries."""
from threading import Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from radioprobe import Device
from radioprobe.connectivity import classify, compare, experiment, network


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
