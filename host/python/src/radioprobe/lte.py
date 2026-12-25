"""Receive-only LTE synchronization candidates, TS 36.211 section 6.11.

The input is one contiguous baseband capture. No RF control or transmission.
"""
from functools import lru_cache
from math import gcd
import numpy as np
from scipy.signal import resample_poly, fftconvolve

FS = 1_920_000
N = 128
BINS = np.r_[-31:0, 1:32]
ROOTS = (25, 29, 34)


def _symbol(sequence):
    grid = np.zeros(N, complex)
    grid[BINS] = sequence
    return np.fft.ifft(grid, norm="ortho")


def _chips(*taps):
    x = [0, 0, 0, 0, 1]
    for i in range(26):
        x.append(sum(x[i+j] for j in taps) % 2)
    return 1 - 2*np.array(x)


@lru_cache(maxsize=3)
def _codes(n2):
    n = np.r_[0:31, 32:63]
    primary = np.exp(-1j*np.pi*ROOTS[n2]*n*(n+1)/63)
    s, c, z = _chips(0, 2), _chips(0, 3), _chips(0, 1, 2, 4)
    codes = np.empty((2, 168, 62), dtype=np.float64)
    k = np.arange(31)
    for group in range(168):
        q0 = group//30
        q = (group + q0*(q0+1)//2)//30
        m0 = (group + q*(q+1)//2) % 31
        m1 = (m0 + q + 1) % 31
        for half, (a, b) in enumerate(((m0, m1), (m1, m0))):
            codes[half, group, ::2] = s[(k+a)%31]*c[(k+n2)%31]
            codes[half, group, 1::2] = s[(k+b)%31]*c[(k+n2+3)%31]*z[(k+a%8)%31]
    return primary, codes.reshape(-1, 62)


def _secondary(x, pos, n2, hz):
    # Distances between useful symbol starts at 1.92 MS/s, normal CP.
    def bins(start):
        v = x[start:start+N]*np.exp(-2j*np.pi*hz*np.arange(N)/FS)
        return np.fft.fft(v)[BINS]
    primary, codes = _codes(n2)
    channel = bins(pos)*primary.conj()
    candidates = []
    # A burst may start within the preceding FDD SSS. Compare only the
    # observed tail against each channel-shaped template, then require CRS.
    if 101 <= pos < 137:
        begin = 137-pos+4
        grid = np.zeros((len(codes), N), complex)
        grid[:, BINS] = codes*channel
        model = np.fft.ifft(grid)[:, begin:]
        obs = x[4:pos-9]*np.exp(-2j*np.pi*hz*np.arange(4, pos-9)/FS)
        norm = np.linalg.norm(model, axis=1)*np.linalg.norm(obs)
        scores = abs(np.einsum("ij,j->i", model.conj(), obs))/np.maximum(norm, 1e-12)
        runner, i = map(int, np.argsort(scores)[-2:])
        if scores[i] >= .7 and scores[i]-scores[runner] >= .18:
            return dict(pci=3*(i%168)+n2, nid1=i%168, duplex="FDD",
                        sss_subframe=5*(i//168), sss_samples=len(obs),
                        sss_score=round(float(scores[i]), 4))
    for mode, gap in (("FDD",137), ("TDD",412)):
        if pos < gap:
            continue
        y = bins(pos-gap)*channel.conj()
        norm = np.linalg.norm(y)*np.sqrt(62)
        if norm <= 1e-12:
            continue
        scores = np.abs(np.einsum("ij,j->i", codes, y))/norm
        for i in np.argsort(scores)[-2:]:
            candidates.append((float(scores[i]), mode, int(i)))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    best, mode, i = candidates[0]
    if best < .65 or best-candidates[1][0] < .12:
        return None
    return dict(pci=3*(i%168)+n2, nid1=i%168, duplex=mode,
                sss_subframe=5*(i//168), sss_score=round(best,4))


def inspect(iq, sample_rate=FS, offset_hz=0):
    """offset_hz is a known channel offset in the original recording."""
    if sample_rate not in (FS, 1600000, 16000000, 40000000, 80000000):
        raise ValueError("Unsupported LTE input rate")
    if not np.isfinite(offset_hz) or abs(offset_hz)+550000 > sample_rate/2:
        raise ValueError("Channel outside the sampled band")
    x = np.asarray(iq, dtype=np.complex128)
    if x.ndim != 1 or not 128 <= len(x) <= (32000 if sample_rate==1600000 else 160000 if sample_rate==16000000 else 20000) or not np.all(np.isfinite(x)):
        raise ValueError("Invalid sample count or nonfinite IQ")
    x = x - x.mean()
    if offset_hz:
        x *= np.exp(-2j*np.pi*offset_hz*np.arange(len(x))/sample_rate)
    if sample_rate != FS:
        sample_rate = int(sample_rate)
        g = gcd(FS, sample_rate)
        x = resample_poly(x, FS//g, sample_rate//g)
    if len(x) < N:
        return dict(status="too_short")
    peak = np.max(np.abs(x))
    if peak < 1e-12:
        return dict(status="no_sync")
    x /= peak
    energy = np.r_[0., np.cumsum(abs(x)**2)]
    norm = np.sqrt(62*np.maximum(1e-10, energy[N:]-energy[:-N]))
    peaks = []
    t = np.arange(N)
    for n2 in range(3):
        ref = _symbol(_codes(n2)[0])
        for coarse in range(-30000,30001,7500):
            wave = ref*np.exp(2j*np.pi*coarse*t/FS)
            score = np.abs(fftconvolve(x, wave[::-1].conj(), mode="valid"))/norm
            # Keep both half-frame opportunities even if the strongest lacks SSS.
            # Suppress nearby correlation sidelobes before searching for
            # the other half-frames in a long capture.
            radius = 40 if len(x)>19200 else 5
            for _ in range(5 if len(x)>19200 else 3):
                pos = int(score.argmax())
                if score[pos] < .58:
                    break
                v = x[pos:pos+N]*wave.conj()
                delta = np.angle(np.vdot(v[:64], v[64:]))*FS/(2*np.pi*64)
                hz = float(coarse+delta)
                strength = abs(np.sum(v*np.exp(-2j*np.pi*delta*t/FS)))/norm[pos]
                if strength >= .70 and abs(hz) <= 33750:
                    peaks.append((float(strength),pos,n2,hz))
                score[max(0,pos-radius):pos+radius+1] = 0
    if not peaks:
        return dict(status="no_sync")
    hits = []
    for strength,pos,n2,hz in sorted(peaks,reverse=True):
        if any(abs(h["sample"]-pos)<6 for h in hits):
            continue
        hit = dict(sample=pos, time_us=round(pos*1e6/FS,2), nid2=n2,
                   residual_hz=round(hz,1), pss_score=round(strength,4))
        secondary = _secondary(x,pos,n2,hz) or {}
        if secondary.get("duplex") == "FDD":
            from .broadcast import validate
            secondary.update(validate(x, pos, hz, secondary["pci"], secondary["sss_subframe"]))
            if "sss_samples" in secondary and secondary["crs"]["status"] != "consistent":
                secondary = {}
        hit.update(secondary)
        hits.append(hit)
    cells = [h for h in hits if "pci" in h]
    if not cells:
        return dict(status="pss_only", **hits[0])
    best = cells[0]
    repeat = any(h["pci"]==best["pci"] and h["duplex"]==best["duplex"]
                 and abs(abs(h["sample"]-best["sample"])-9600)<=2
                 and h["sss_subframe"]!=best["sss_subframe"] for h in cells[1:])
    if best["duplex"]=="FDD" and len(x)>=19200:
        matches = [h for h in cells if h["pci"]==best["pci"] and h["duplex"]=="FDD"]
        intervals = []
        for h in matches:
            delta = abs(h["sample"]-best["sample"])
            periods = round(delta/9600)
            opposite = h["sss_subframe"]!=best["sss_subframe"]
            if periods and abs(delta-9600*periods)<=2 and opposite==bool(periods%2):
                intervals.append(5*periods)
        best["sync_intervals_ms"] = sorted(set(intervals))
        start = (best["sample"]-832-best["sss_subframe"]*1920)%19200
        # A weak subframe-zero PSS need not preclude decoding the MIB.
        # Test only the same PCI and CFO at the predicted grid. Never
        # promote this to a second observed synchronization peak.
        if best["sss_subframe"] == 5 and best["crs"]["status"] == "consistent":
            for pos in (best["sample"]-9600, best["sample"]+9600):
                if pos < 832 or pos+138+3*137+128 > len(x):
                    continue
                check = validate(x, pos, best["residual_hz"], best["pci"], 0)
                if check.get("pbch", {}).get("status") == "crc_ok":
                    best["verified_mib"] = dict(start_1920k=pos-832, **check)
                    break
        if intervals and start+19200 <= len(x):
            best["frame_start_1920k"] = start
            # Normal CP, 20 slots of 960 samples. Score each millisecond
            # independently so a strong first slot cannot mask a weak tail.
            pairs = np.concatenate([np.arange(10 if i==0 else 9)+137*i+(i>0)
                                    for i in range(7)])
            indices = start+np.arange(20)[:,None]*960+pairs
            a,b = (x[indices+k].reshape(10,-1) for k in (0,128))
            corr = abs((a.conj()*b).sum(axis=1))
            power = np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1)
            best["normal_cp_scores"] = np.round(corr/np.maximum(power,1e-12),3).tolist()
            if sample_rate==1600000:
                best["frame_start_1600k"] = round(start*5/6)
    return dict(status="candidate", repeated=repeat, **best)


def example():
    """Offline synthetic TDD pair in two half-frames, PCI 137."""
    x = np.zeros(11520, complex)
    p, s = _codes(2)
    for half in range(2):
        pos = 900+9600*half
        x[pos:pos+N] = _symbol(p)
        x[pos-412:pos-412+N] = _symbol(s[45+168*half])
    return x*np.exp(2j*np.pi*3200*np.arange(len(x))/FS)
