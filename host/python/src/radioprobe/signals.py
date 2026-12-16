"""Host analysis of passive surveys. Time and signal units follow protocol 1."""
from collections import defaultdict, deque
from statistics import median

import numpy as np
from scipy.signal import lombscargle

from .monitor import fingerprint, compare


def periodicity(points):
    """Rank a sinusoidal candidate in unevenly sampled (ms, dBm) points."""
    if len(points) < 64:
        return {"reason": "Need 64 sweeps"}
    x, y = np.asarray(points[-4096:], dtype=float).T
    x = (x - x[0]) / 1000
    if not np.isfinite(x+y).all() or (np.diff(x) <= 0).any() or np.ptp(y) < 3:
        return {"reason": "Insufficient variation or invalid time"}
    low, high = 3/x[-1], 0.45/np.median(np.diff(x))
    if high <= low:
        return {"reason": "Insufficient coverage"}
    freq = np.linspace(low, high, min(8192, max(256, int(5*x[-1]*high))))
    power = lombscargle(x, y, 2*np.pi*freq, normalize=True, floating_mean=True)
    best = np.argmax(power)
    return dict(seconds=round(float(1/freq[best]), 3), score=round(float(power[best]), 4),
                count=len(x), span_s=round(float(x[-1]), 2))


class ChannelState:
    """Compare normalized CSI shapes only on the same channel."""
    def __init__(self):
        self.previous = {}
        self.history = defaultdict(lambda: deque(maxlen=24))

    def measure(self, row):
        ch = row["channel"]
        values = row["rms"]
        if row["frames"] < 3 or None in values or not sum(values):
            self.previous.pop(ch, None)
            return {"state": "sparse"}
        shape = np.array(values)/sum(values)
        prev = self.previous.get(ch)
        self.previous[ch] = row["t_ms"], shape
        if not prev or (row["t_ms"]-prev[0]) % 2**32 > 2000:
            return {"state": "waiting"}
        diff = round(float(np.abs(shape-prev[1]).sum()) * 50, 2)
        hist = self.history[ch]
        state, limit = "learning", None
        if len(hist) >= 5:
            mid = median(hist)
            limit = round(max(5, mid + 5*median(abs(v-mid) for v in hist)), 2)
            state = "change" if diff > limit else "steady"
        hist.append(diff)
        return dict(state=state, change=diff, limit=limit)


class Spectrum:
    def __init__(self):
        self.history = deque(maxlen=9)

    def measure(self, frames):
        point = fingerprint(frames)
        if not self.history:
            self.history.append(point)
            return dict(**point, changed_channels=[], learned=0)
        base = {k: [median(c) for c in zip(*(p[k] for p in self.history))]
                for k in ("median_dbm", "hits")}
        change = compare(base, point)
        n = len(self.history)
        self.history.append(point)
        return dict(**point, **change, learned=n)


class Trigger:
    """Extract bounded pre/post clips, keeping the full underlying stream."""
    def __init__(self, threshold):
        self.threshold = threshold
        self.before = deque(maxlen=10)
        self.active = None

    def finish(self):
        result, self.active = self.active, None
        self.before.clear()
        if result:
            result["post"] = len(result["rows"])-result["pre"]-1
        return result

    def push(self, sample):
        result = None
        peak = max(sample["power_dbm"])
        if self.before and sample["ms"] - self.before[-1]["ms"] > 500:
            result = self.finish()
        if not self.active and peak >= self.threshold:
            self.active = dict(start=sample["ms"], pre=len(self.before), rows=list(self.before),
                               channel=11+sample["power_dbm"].index(peak), peak=peak)
        self.before.append(sample)
        if self.active:
            self.active["rows"].append(sample)
            if peak > self.active["peak"]:
                self.active.update(channel=11+sample["power_dbm"].index(peak), peak=peak)
            if len(self.active["rows"]) == self.active["pre"]+11:
                result, self.active = self.active, None
                result["post"] = 10
        return result


def proximity(bins):
    """Robust recent signal level and direction, without a distance estimate."""
    valid = [v for v in bins if v is not None]
    if not valid or all(v is None for v in bins[-3:]):
        return {"level": None, "direction": "missing"}
    delta = median(valid[-3:])-median(valid[:3]) if len(valid) >= 6 else None
    direction = "few samples" if delta is None else (
        "stronger" if delta >= 4 else "weaker" if delta <= -4 else "steady")
    return dict(level=median(valid[-3:]), direction=direction)
