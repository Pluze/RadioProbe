"""Fixed-link captures include a quiet baseline and two independent rate windows."""
from math import cos, pi
import unittest
from unittest.mock import Mock

import numpy as np

from radioprobe.sensing import analyze, capture


def scene(rate=0):
    rows = []
    for i in range(360):
        t = (2**32-5000+i*201) % 2**32
        cycle = .03*cos(2*pi*rate*i*.201) if rate and i >= 60 else 0
        rms = [round(40*(1+(-1)**k*cycle), 2) for k in range(32)]
        rows.append(dict(seq=i, type="sample", t_ms=t, span_ms=201, channel=6,
                         phy=1, bytes=128, frames=2, rejected=0, rssi_dbm=-55,
                         sample_ms=(t+10) % 2**32, rms=rms))
    return rows


class SensingTests(unittest.TestCase):
    def test_coverage_distribution(self):
        rows = scene()
        for row in rows[120:180]:
            row.update(frames=0,sample_ms=None,rssi_dbm=None,rms=None)
        result = analyze(rows)
        self.assertEqual(result["coverage_by_sixth"],[60,60,0,60,60,60])
        self.assertIsNone(result["breathing_bpm"])

    def test_rate_and_clock_wrap(self):
        for f in (.16, .25, .38):
            result = analyze(scene(f))
            self.assertEqual(result["motion"], "quiet")
            self.assertAlmostEqual(result["breathing_bpm"], f*60, delta=.3)

    def test_isolated_bins_cannot_vote_for_themselves(self):
        for count in (1, 2, 6, 8):
            rows = scene()
            for i, row in enumerate(rows):
                # Unequal static levels plus common gain and a few periodic groups.
                amplitude = 1.2*cos(2*pi*.25*i*.201) if i >= 60 else 0
                row["rms"] = [(30+k+(amplitude if k < count else 0))*(1+.03*cos(.29*i))
                              for k in range(32)]
            result = analyze(rows)
            self.assertEqual(result["tested_groups"], 32)
            self.assertEqual(result["supporting_groups"], count)
            if count <= 6:
                self.assertIsNone(result["breathing_bpm"])
                self.assertNotIn("half_rates", result)
            else:
                for rate in result["half_rates"]:
                    self.assertAlmostEqual(rate, 15, delta=.3)

    def test_timed_motion_intervals_and_gap(self):
        rows = scene()
        for pos in (100, 200):
            for r in rows[pos:pos+10:2]:
                r["rms"] = [10, 70]*16
        result = analyze(rows)
        self.assertEqual(result["motion"], "possible_motion")
        self.assertEqual(result["max_gap_ms"], 201)
        first, second = result["motion_intervals"]
        for run, pos in ((first, 100), (second, 200)):
            self.assertLessEqual(run["start_ms"], pos*201+106)
            self.assertGreaterEqual(run["end_ms"], (pos+8)*201+105)
            self.assertLess(run["end_ms"]-run["start_ms"], 2300)
        self.assertLess(first["end_ms"], second["start_ms"])
        self.assertEqual(analyze(scene())["motion_intervals"], [])
        for row in rows:
            row.update(frames=0, rms=None, sample_ms=None, rssi_dbm=None)
        empty = analyze(rows)
        self.assertIsNone(empty["motion_intervals"])
        self.assertEqual(empty["max_gap_ms"], empty["duration_ms"])

    def test_motion_and_unstable_reference(self):
        for start, reason in ((12,"unstable_baseline"), (170,"motion")):
            rows = scene(.25)
            for row in rows[start:start+10:2]:
                row["rms"] = [12, 75]*16
            result = analyze(rows)
            self.assertEqual(result["reason"], reason)
            self.assertIsNone(result["breathing_bpm"])

    def test_silence_noise_common_gain_and_disagreement(self):
        rng = np.random.default_rng(41)
        noise, gain = scene(), scene()
        for i, row in enumerate(noise):
            row["rms"] = rng.normal(40,.5,32).tolist()
            gain[i]["rms"] = [40+cos(i*.32)]*32
        for rows in (noise, gain, scene(), scene(.9), scene(.23)[:210]+scene(.4)[210:]):
            self.assertIsNone(analyze(rows)["breathing_bpm"])

    def test_sparse_discontinuous_and_invalid(self):
        rows = scene(.25)
        for row in rows[120:127]:
            row.update(frames=0, rms=None, sample_ms=None, rssi_dbm=None)
        self.assertEqual(analyze(rows)["reason"], "irregular_timing")
        for row in rows[:100]:
            row.update(frames=0, rms=None, sample_ms=None, rssi_dbm=None)
        self.assertEqual(analyze(rows)["motion"], "unknown")
        for bad in (dict(t_ms=4), dict(channel=1), dict(seq=0), dict(phy=3),
                    dict(rms=[float("nan")]*32), dict(rms=[]), dict(sample_ms=-1), dict(rssi_dbm=100)):
            rows = scene()
            rows[120].update(bad)
            with self.assertRaises(ValueError):
                analyze(rows)

    def test_missing_fields_rejected(self):
        for key in ("rms", "rssi_dbm", "sample_ms", "t_ms", "channel"):
            rows = scene()
            del rows[0][key]
            with self.assertRaises(ValueError):
                analyze(rows)

    def test_handshake_and_privacy(self):
        info = dict(boot=2, elf_sha256="abc", capabilities=["wifi.sense"])
        board = Mock()
        board.run.side_effect = [[info], scene(.25), [dict(info,boot=3)],
                                 [info], scene(.25), [info]]
        with self.assertRaisesRegex(RuntimeError, "restarted"):
            capture(board, "41")
        self.assertNotIn("ssid", str(capture(board, "41")))
        for raw in ("00", "zz", "", "41"*33):
            with self.assertRaises(ValueError):
                capture(board, raw)
