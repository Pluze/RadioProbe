"""Offline analysis of one consented, fixed Wi-Fi link. No person identification."""
import re

import numpy as np
from scipy import signal


def peak(values, hz, evidence=None):
    """Find a shared periodic component. Reject isolated bins and broadband noise."""
    freq, power = signal.periodogram(values, fs=hz, axis=0, window="hann",
                                     detrend="linear", nfft=max(2048, len(values)))
    band = (freq >= .12) & (freq <= .50)
    search = (freq >= .05) & (freq <= 1.7)
    total = power[search].sum(axis=0)
    fraction = power / np.maximum(total, 1e-15)
    strongest = freq[search][np.argmax(fraction[search], axis=0)]
    center = freq[band][np.argmax(fraction[band].sum(axis=1))]
    near = np.abs(freq-center) <= .035
    share = fraction[near].sum(axis=0)
    support = (np.abs(strongest-center) <= .035) & (total > 1e-12)
    votes = int(np.count_nonzero(support))
    if evidence is not None:
        evidence.update(supporting_groups=votes, tested_groups=values.shape[1])
    if (votes < max(4, int(np.ceil(values.shape[1]*.2)))
            or share.mean() < .10 or np.count_nonzero(share > .22) < 2):
        return None
    return float(center)


def motion_intervals(active, grid):
    """Bound clusters by the actual large changes within each five-window vote."""
    result = []
    for i in np.flatnonzero(np.convolve(active.astype(int), np.ones(5), mode="valid") >= 3):
        hits = i + np.flatnonzero(active[i:i+5])
        start, end = (round(float(grid[j])*1000) for j in (hits[0], hits[-1]+1))
        if result and start <= result[-1]["end_ms"]:
            result[-1]["end_ms"] = end
        else:
            result.append(dict(start_ms=start, end_ms=end))
    return result


def analyze(rows):
    """Keep missing measurements distinct from a quiet room."""
    if len(rows) != 360:
        raise ValueError("Incomplete CSI capture")
    times, bins = [], []
    if any(not isinstance(row, dict) or not {"rms", "sample_ms", "rssi_dbm"} <= row.keys()
           for row in rows):
        raise ValueError("Missing CSI fields")
    first = rows[0]
    link = tuple(first.get(k) for k in ("channel", "phy", "bytes"))
    start = first.get("t_ms")
    if type(start) is not int or not 0 <= start < 2**32:
        raise ValueError("Invalid CSI start time")
    rejected = frames = elapsed = 0
    for i, row in enumerate(rows):
        keys = ("seq", "channel", "phy", "bytes", "t_ms", "span_ms", "frames", "rejected")
        if (any(type(row.get(k)) is not int for k in keys)
                or tuple(row[k] for k in keys[1:4]) != link or row["seq"] != i
                or not 1 <= link[0] <= 14 or not 0 <= link[1] <= 15
                or not 68 <= link[2] <= 2048 or link[2] % 2
                or row["t_ms"] != (start+elapsed) % 2**32 or not 200 <= row["span_ms"] <= 400
                or row["frames"] > 512 or min(row["frames"], row["rejected"]) < 0):
            raise ValueError("Invalid CSI link or timing")
        values = row["rms"]
        if values is not None:
            if (not row["frames"] or type(row["sample_ms"]) is not int or
                    not 0 <= row["sample_ms"] < 2**32 or type(row["rssi_dbm"]) is not int
                    or not -127 <= row["rssi_dbm"] <= 20
                    or not isinstance(values, list) or len(values) != 32
                    or any(type(v) not in (int, float) or not 0 <= v <= 181.02 for v in values)):
                raise ValueError("Invalid CSI coefficients")
            offset = (row["sample_ms"]-row["t_ms"]) % 2**32
            if offset > row["span_ms"]:
                raise ValueError("CSI timestamp outside window")
            if sum(values) >= 32:
                times.append((elapsed+(offset+row["span_ms"])/2)/1000)
                bins.append(values)
        elif row["frames"] or row["sample_ms"] is not None or row["rssi_dbm"] is not None:
            raise ValueError("Inconsistent empty CSI window")
        frames += row["frames"]
        rejected += row["rejected"]
        elapsed += row["span_ms"]
    result = dict(channel=link[0], phy=link[1], bytes=link[2], windows=len(rows),
                  usable=len(times), frames=frames, rejected=rejected, duration_ms=elapsed,
                  max_gap_ms=round(float(max(np.diff([0, *times, elapsed/1000])))*1000),
                  motion="unknown", motion_intervals=None, breathing_bpm=None,
                  reason="insufficient_coverage")
    edges = np.linspace(0, elapsed/1000, 7)
    result["coverage_by_sixth"] = np.histogram(times, bins=edges)[0].tolist()
    if len(times) < 324 or times[0] > .6 or elapsed/1000-times[-1] > .6:
        return result
    if np.max(np.diff(times)) > .8 or np.min(np.diff(times)) <= 0 or elapsed > 78000:
        return dict(result, reason="irregular_timing")
    # Divide out common gain before measuring shape changes on the same link.
    a = np.asarray(bins, dtype=float)
    a /= a.mean(axis=1, keepdims=True)
    x = np.linspace(times[0], times[-1], 360)
    y = np.array([np.interp(x, times, col) for col in a.T]).T
    hz = 359/(x[-1]-x[0])
    reference = np.median(y[:60], axis=0)
    change = np.sqrt(np.mean(np.diff(y, axis=0)**2, axis=1))
    base = np.median(change[:59])
    mad = np.median(np.abs(change[:59]-base))
    limit = max(.065, base+8*mad)
    if base > .085 or np.count_nonzero(change[:59] > limit) >= 3:
        return dict(result, reason="unstable_baseline")
    active = change[59:] > limit
    intervals = motion_intervals(active, x[59:])
    movement = bool(intervals)
    result.update(motion="possible_motion" if movement else "quiet",
                  motion_intervals=intervals, changed_windows=int(active.sum()), threshold=round(float(limit), 4))
    if movement or active.any():
        return dict(result, reason="motion" if movement else "transient")
    # The mean used for motion spreads a single oscillating bin into every
    # quiet bin. Divide by the median relative gain before interpolation so
    # one group cannot supply its own corroboration in the breathing test.
    use = reference > .1
    if np.count_nonzero(use) < 8:
        return dict(result, motion="unknown", reason="weak_coefficients")
    relative = a[:, use] / reference[use]
    gain = np.median(relative, axis=1, keepdims=True)
    if np.any(gain <= 0):
        return dict(result, motion="unknown", reason="weak_coefficients")
    data = np.array([np.interp(x[60:], times, col) for col in (relative/gain).T]).T
    center = peak(data, hz, result)
    if center is None:
        return dict(result, reason="no_shared_peak")
    halves = [peak(half, hz) for half in np.split(data, 2)]
    if any(f is None or abs(f-center) > .035 for f in halves):
        return dict(result, reason="inconsistent_peak")
    return dict(result, breathing_bpm=round(center*60, 1), reason="periodic_candidate",
                half_rates=[round(f*60, 1) for f in halves])


def capture(board, target, stop=None):
    if (not isinstance(target, str) or not re.fullmatch(r"(?:[0-9a-f]{2}){1,32}", target)
            or 0 in bytes.fromhex(target)):
        raise ValueError("Invalid CSI network")
    before, = board.run("system.info")
    if "wifi.sense" not in before["capabilities"]:
        raise ValueError("Firmware lacks wifi.sense")
    rows = [f for f in board.run("wifi.sense", ssid_hex=target, stop_event=stop)
            if f["type"] == "sample"]
    after, = board.run("system.info")
    if any(before[k] != after[k] for k in ("boot", "elf_sha256")):
        raise RuntimeError("Board restarted during CSI capture")
    return analyze(rows)
