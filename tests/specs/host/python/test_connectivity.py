"""Synthetic checks for explicit survey, transport and pairing boundaries."""
from threading import Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from radioprobe import Device
from radioprobe.connectivity import (_match, classify, compare, comparison_stats, experiment,
                                     network, recovered_runs)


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

    def test_worker_times_and_nearest_unused_pair(self):
        attempts = [((5.9, 3), (5.8, 4)), ((5.3, 5), (4.9, 0))]
        self.assertEqual(_match(5, attempts), ([5, 0], [300, -100]))
        self.assertEqual(_match(5, attempts), ([3, 4], [900, 800]))
        self.assertEqual(_match(5, attempts), (None, None))
        for starts in ((4.0999, 5), (5, 5.9001), (4.5, 5.5)):
            pending = [((starts[0], -1), (starts[1], -1))]
            self.assertEqual(_match(5, pending), (None, None))
            self.assertEqual(len(pending), 1)

    @patch("radioprobe.connectivity._timed_tcp", return_value=(20.1, -1))
    @patch("radioprobe.connectivity.time.monotonic", return_value=19.)
    def test_late_workers_cannot_claim_a_shared_outage(self, clock, attempts):
        progress, row, summary = list(compare(Board(), "41", 1))
        self.assertEqual(attempts.call_count, 2)
        self.assertEqual(row["outcome"], "unpaired")
        for field in ("skew_ms", "host_offsets_ms", "host_ms"):
            self.assertIsNone(row[field])
        self.assertEqual(summary["comparison"]["paired"], 0)
        self.assertIsNone(summary["comparison"]["max_abs_offset_ms"])
        self.assertEqual(summary["comparison"]["host"][0]["failed"], 0)
        self.assertFalse(summary["recovered_runs"])

    def test_percentiles_keep_targets_and_failures_separate(self):
        rows = [dict(host_offsets_ms=[-3, 20], probe_ms=[i, -1], host_ms=[0, 5])
                for i in reversed(range(1, 21))]
        rows += [dict(host_offsets_ms=[-400, 2], probe_ms=[-1, -1], host_ms=[-1, 30]),
                 dict(host_offsets_ms=None, probe_ms=[500, 20], host_ms=None)]
        stats = comparison_stats(rows)
        self.assertEqual((stats["paired"], stats["max_abs_offset_ms"]), (21, 400))
        self.assertEqual(stats["probe"][0], dict(success=20, failed=1, p50_ms=10, p95_ms=19))
        self.assertEqual(stats["probe"][1], dict(success=0, failed=21, p50_ms=None, p95_ms=None))
        self.assertEqual(stats["host"][0], dict(success=20, failed=1, p50_ms=0, p95_ms=0))
        self.assertEqual(stats["host"][1], dict(success=21, failed=0, p50_ms=5, p95_ms=5))

    @patch("radioprobe.connectivity.tcp", return_value=10)
    def test_filtered_echo_is_independent_of_tcp(self, tcp):
        class Filtered(Board):
            def run(self, op, **params):
                if op == "system.info":
                    info, = super().run(op, **params)
                    yield dict(info, capabilities=["wifi.path"])
                    return
                for row in super().run(op, **params):
                    yield dict(row, gateway_ms=-1, gateway_lead_ms=401, tcp1_ms=5, tcp2_ms=6)

        progress, row, summary = list(compare(Filtered(), "41", 1, gateway=True))
        self.assertEqual(row["outcome"], "ok")
        self.assertEqual(min(row["host_offsets_ms"]), row["skew_ms"])
        self.assertEqual(summary["gateway_by_outcome"]["ok"],
                         dict(reply=0, no_reply=1, unavailable=0))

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
        self.assertEqual(rows[-1]["gateway_by_outcome"], {
            "probe_failed": dict(reply=1, no_reply=0, unavailable=0),
            "unpaired": dict(reply=0, no_reply=1, unavailable=1)})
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

class ArpContract(unittest.TestCase):
    def test_reply_timeout_and_missing(self):
        from radioprobe.connectivity import gateway_fields
        row = dict(gateway_ms=5, gateway_lead_ms=6, round_ms=401)
        for value in (0, 399, -1, None):
            self.assertEqual(gateway_fields(dict(row, arp_ms=value))["arp_ms"], value)
        for value in (False, -2, 400, 0.5):
            with self.assertRaises(ValueError):
                gateway_fields(dict(row, arp_ms=value))
        with self.assertRaises(ValueError):
            gateway_fields(row)

    def test_phase_boundaries_gaps_and_unavailable_arp(self):
        from radioprobe.pathwatch import summarize
        def row(seq, v, arp=-1):
            return dict(type="sample", seq=seq, epoch=seq, boot=1, arp_ms=arp,
                        tcp1_ms=v, tcp2_ms=v, host_ms=[v,v], gateway_ms=-1)
        result = summarize([row(19,5,0),row(20,-1),row(21,-1,None),
                            row(22,None),row(23,-1),row(309,-1)], 0)
        self.assertEqual(result["paired"],5)
        self.assertEqual(result["phase"]["inside"],dict(samples=3,failed=2))
        self.assertEqual(result["arp"]["joint_failure"],dict(reply=0,timeout=3,missing=1))
        self.assertEqual([e["observed_onset"] for e in result["segments"]],[True,False,False])

    def test_sparse_path(self):
        from radioprobe.pathwatch import watch, summarize
        class Probe:
            def run(self, op, **kwargs):
                if op=="system.info":
                    yield dict(path_arp_hz=1,path_tcp_every=True,boot=1)
                    return
                n = kwargs["tcp_every"]
                for i in range(6):
                    skip = not n or bool(i%n)
                    v = None if skip else -1
                    yield dict(type="sample",seq=i,round_ms=400,tcp_skipped=skip,
                               tcp1_ms=v,tcp2_ms=v,arp_ms=-1,gateway_ms=-1)
        for n,calls,skipped in [(0,0,6),(2,4,3)]:
            with patch("radioprobe.pathwatch._connect",side_effect=lambda ip,t:(t,-1)) as connect, patch(
                    "radioprobe.pathwatch.time.monotonic",side_effect=[i+.4 for i in range(6)]):
                rows = list(watch(Probe(),"41",6,tcp_every=n))
                self.assertEqual(connect.call_count,calls)
            for row in rows:
                row["epoch"]=row["seq"]
            result = summarize(rows,0)
            self.assertEqual(result["tcp_skipped"],skipped)
            self.assertEqual(result["paired"],calls//2)
            self.assertEqual([e["samples"] for e in result["gateway_segments"]],[6])
            rows[3]["boot"]=2
            self.assertEqual(len(summarize(rows,0)["gateway_segments"]),3)
        for n in [-1,61,True,1.5]:
            with self.assertRaises(ValueError):
                list(watch(Probe(),"41",tcp_every=n))

    def test_watch_retain_late_host(self):
        from radioprobe.pathwatch import watch
        class Probe:
            def run(self, op, **kwargs):
                if op == "system.info":
                    yield dict(path_arp_hz=1, boot=1)
                    return
                for i in range(3):
                    yield dict(type="sample", seq=i, round_ms=400)
        def connect(ip, deadline):
            return deadline + (0.14 if deadline < 2 else 0.001), 12
        with patch("radioprobe.pathwatch._connect", connect), patch(
                "radioprobe.pathwatch.time.monotonic", side_effect=[.4,1.4,2.4]):
            rows = list(watch(Probe(), "41", 3))
        self.assertEqual([r["pairing"] for r in rows], ["calibration","skew","paired"])
        self.assertIsNone(rows[1]["host_ms"])
        self.assertEqual(rows[1]["host_raw_ms"],[12,12])
        self.assertEqual(rows[2]["host_ms"],[12,12])

    def test_extended_path_heartbeat_and_limits(self):
        board = Device.__new__(Device)
        sent = []
        def send(op, **kw):
            sent.append((op, kw))
            return len(sent)
        board.send = send
        frames = iter([dict(id=1, type="accepted")] + [
            dict(id=1, type="sample", seq=i, gateway_ms=2, gateway_lead_ms=3)
            for i in range(241)] + [dict(id=1, type="done", status="complete")])
        board.receive = lambda timeout: next(frames)
        for op, params in [("wifi.check", {}), ("wifi.path", {})]:
            with self.assertRaises(ValueError):
                list(board.run(op, samples=241, **params))
        with self.assertRaises(ValueError):
            list(board.run("wifi.path", samples=86401, arp_1hz=True))
        self.assertEqual(len(list(board.run("wifi.path", samples=241, arp_1hz=True))), 243)
        self.assertEqual(sent[1:], [("system.info", {"job_id":1})]*25)
