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
    def test_rate_and_clock_wrap(self):
        for f in (.16, .25, .38):
            result = analyze(scene(f))
            self.assertEqual(result["motion"], "quiet")
            self.assertAlmostEqual(result["breathing_bpm"], f*60, delta=.3)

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
                    dict(rms=[float("nan")]*32), dict(rms=[]), dict(sample_ms=-1)):
            rows = scene()
            rows[120].update(bad)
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
