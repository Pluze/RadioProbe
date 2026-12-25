"""Receive-only ESP-SDR protocol 6. A record is one contiguous IQ burst."""
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from functools import lru_cache
import json
import os
import re
import secrets
import subprocess
import sys
import tarfile
import time
import zlib

import numpy as np
import serial

RATES = {16: 6, 40: 1, 80: 0}
DUAL = 28672
SIZES = (1024, 2048, 4096, 8192, 16380)


def settings(mhz, rate, count, bits, *, wide=False, integrated=False):
    low, high = (1960, 2670) if wide else (2400, 2483)
    dual = integrated and count==DUAL and rate==16 and bits==10
    if (any(type(x) is not int for x in (mhz, rate, count, bits)) or
            not low <= mhz <= high or rate not in RATES or
            (count not in SIZES and not dual) or bits not in (8, 10)):
        raise ValueError("Invalid receiver settings")


def unpack(payload, bits):
    if bits == 8:
        pairs = np.frombuffer(payload, dtype=np.int8).reshape(-1, 2).astype(np.float32)
    elif bits == 10:
        # Two signed IQ pairs per five-byte little-endian group.
        octets = np.frombuffer(payload, dtype=np.uint8).reshape(-1, 5).astype(np.uint64)
        words = np.sum(octets << np.arange(0, 40, 8, dtype=np.uint64), axis=1)
        fields = (words[:, None] >> np.arange(0, 40, 10, dtype=np.uint64)) & 1023
        pairs = (fields ^ 512).astype(np.float32).reshape(-1, 2) - 512
    else:
        raise ValueError("Unknown IQ encoding")
    return (pairs[:, 0] - 1j * pairs[:, 1]) / (1 << (bits - 1))


@lru_cache(maxsize=8)
def _window(n):
    w = np.hanning(n)
    w.flags.writeable = False
    return w


def tone_estimate(ac, amplitude, rate):
    """Refine one isolated tone using phase over a half-record lag."""
    n = len(ac)
    peak = int(np.argmax(amplitude))
    if peak < 2 or peak >= n-2 or abs(peak-n//2) < 3:
        return None
    power = amplitude**2
    total = power.sum()
    if not total or power[peak-1:peak+2].sum() < .95*total:
        return None
    lag = n//2
    left, right = ac[:-lag], ac[lag:]
    cross = np.vdot(left, right)
    norm = np.sqrt(np.vdot(left, left).real*np.vdot(right, right).real)
    if not norm or abs(cross) < .98*norm:
        return None
    # The FFT chooses the nearest phase branch; reject inconsistent peaks.
    coarse = (peak-n//2)/n
    turns = np.angle(cross)/(2*np.pi)
    refined = (turns + round(coarse*lag-turns))/lag
    if abs(refined-coarse)*n > .52:
        return None
    return dict(offset_hz=round(float(refined*rate*1e6), 2),
                coherence=round(min(1., float(abs(cross)/norm)), 5))


def burst_quality(iq, bits, rate, ac, amplitude):
    """Describe one capture, before display pooling. Values are uncalibrated."""
    def db(value):
        return round(float(20*np.log10(value)), 2) if value > 0 else None

    rms = np.sqrt(np.mean(np.abs(ac)**2))
    edge = 1 - 1/(1 << (bits-1))
    near = np.maximum(np.abs(iq.real), np.abs(iq.imag)) >= edge
    flat = [name for name, part in (("I", iq.real), ("Q", iq.imag)) if np.ptp(part) == 0]
    cumulative = np.cumsum(amplitude**2)
    span = None
    if cumulative[-1] > 0:
        lo, hi = np.searchsorted(cumulative, np.array([.005, .995])*cumulative[-1])
        span = round(float((hi-lo+1)*rate*1000/len(iq)), 3)
    return dict(near_full_scale=int(near.sum()), flat=flat, dc_dbfs=db(abs(iq.mean())),
                ac_rms_dbfs=db(rms), crest_db=db(np.max(np.abs(ac))/rms) if rms else None,
                span99_khz=span)


@dataclass
class Burst:
    mhz: int
    rate: float
    bits: int
    iq: np.ndarray
    source: str
    timestamp: str
    ring: dict | None = None
    banks: dict | None = None
    frame: dict | None = None

    def spectrum(self):
        n = len(self.iq)
        window = _window(n)
        iq = self.iq.astype(np.complex128, copy=False)
        ac = iq - iq.mean()
        amplitude = np.abs(np.fft.fftshift(np.fft.fft(ac * window))) / window.sum()
        quality = burst_quality(iq, self.bits, self.rate, ac, amplitude)
        quality["tone"] = (None if quality["flat"] or quality["near_full_scale"]
                           else tone_estimate(ac, amplitude, self.rate))
        db = 20 * np.log10(np.maximum(amplitude, 1e-7))
        peak = int(np.argmax(db))
        # Peak pooling for display only. Keep full precision IQ for export.
        bins = np.maximum.reduceat(db, np.arange(0, n, (n + 1023)//1024))
        return dict(frame=self.frame, ring=self.ring, banks=self.banks, mhz=self.mhz, rate=self.rate, bits=self.bits, count=n,
                    timestamp=self.timestamp, source=self.source, quality=quality,
                    peak=self.mhz + (peak-n//2)*self.rate/n if db[peak] > -140 else None,
                    level=round(float(db[peak]), 2), floor=round(float(np.median(db)), 2),
                    bins=bins.round(2).tolist(),
                    i=self.iq.real[:192].tolist(), q=self.iq.imag[:192].tolist())

    def archive(self):
        meta = {"global": {"core:datatype": "cf32_le", "core:version": "1.0.0",
                           "core:sample_rate": int(self.rate*1000000),
                           "core:recorder": f"RadioProbe {self.source} {self.bits}bit"},
                "captures": [{"core:sample_start": 0, "core:frequency": self.mhz*1000000,
                              "core:datetime": self.timestamp}], "annotations": []}
        if self.frame:
            meta["global"]["core:description"] = "Frame IQ " + json.dumps(self.frame)
        if self.banks:
            meta["global"]["core:description"] = "Dual IQ " + json.dumps(self.banks)
        if self.ring:
            meta["global"]["core:description"] = "Rolling IQ " + json.dumps(self.ring)
        result = BytesIO()
        with tarfile.open(fileobj=result, mode="w") as tar:
            for ext, data in (("meta", json.dumps(meta).encode()),
                              ("data", self.iq.astype("<c8").tobytes())):
                entry = tarfile.TarInfo("burst/burst.sigmf-" + ext)
                entry.size = len(data)
                tar.addfile(entry, BytesIO(data))
        return result.getvalue()


def replay(raw):
    """Read only RadioProbe's own bounded, uncompressed SigMF subset."""
    if len(raw) > 270336:
        raise ValueError("Archive too large")
    with tarfile.open(fileobj=BytesIO(raw), mode="r:") as tar:
        files = {}
        for entry in tar:
            if (not entry.isfile() or entry.name not in ("burst/burst.sigmf-meta", "burst/burst.sigmf-data")
                    or entry.name in files or not 0 < entry.size <= 32000*8):
                raise ValueError("Unexpected archive entry")
            files[entry.name] = tar.extractfile(entry).read()
    if set(files) != {"burst/burst.sigmf-meta", "burst/burst.sigmf-data"}:
        raise ValueError("Incomplete SigMF recording")
    meta = json.loads(files["burst/burst.sigmf-meta"])
    info = meta["global"]
    capture, = meta["captures"]
    label = re.fullmatch(r"RadioProbe (C6SDR|Synthetic|RadioProbe) (8|10|14)bit", info["core:recorder"])
    if not label or info["core:datatype"] != "cf32_le" or capture["core:sample_start"] != 0:
        raise ValueError("Unsupported recording")
    rate, r = divmod(info["core:sample_rate"], 1000000)
    mhz, f = divmod(capture["core:frequency"], 1000000)
    bits = int(label[2])
    iq = np.frombuffer(files["burst/burst.sigmf-data"], dtype="<c8")
    frame = None
    note = info.get("core:description","")
    if info["core:sample_rate"]==1600000:
        if (label[1]!="RadioProbe" or not isinstance(note,str) or not note.startswith("Frame IQ ")
                or (len(iq),bits) not in ((16000,14),(32000,8)) or not 1960<=mhz<=2670):
            raise ValueError("Invalid frame metadata")
        frame = frame_stats(json.loads(note[9:]),len(iq))
        rate,r = 1.6,0
    else:
        settings(mhz, rate, len(iq), bits, wide=label[1]!="Synthetic", integrated=label[1]=="RadioProbe")
    if (r or f or not np.isfinite(iq).all() or np.max(np.abs(iq.real)) > 1
            or np.max(np.abs(iq.imag)) > 1):
        raise ValueError("Invalid recording")
    stamp = capture["core:datetime"]
    datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S.%fZ")
    note = info.get("core:description","")
    ring = None
    if isinstance(note,str) and note.startswith("Rolling IQ "):
        if label[1] != "RadioProbe" or len(iq) > 8192:
            raise ValueError("Invalid rolling recording")
        ring = ring_stats(json.loads(note[11:]))
    banks = None
    if len(iq)==DUAL:
        if not isinstance(note,str) or not note.startswith("Dual IQ "):
            raise ValueError("Missing bank boundary")
        banks = bank_stats(json.loads(note[8:]))
    return Burst(mhz, rate, bits, iq, label[1], stamp, ring, banks, frame)


def utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Receiver:
    def __init__(self, port):
        # Native USB reports baud 0. Avoid platform-specific UART speed ioctls.
        self.stream = serial.Serial(None, 115200, timeout=.15, write_timeout=1,
                                    exclusive=True if os.name == "posix" else None)
        self.stream.dtr = self.stream.rts = False
        self.stream.port = port
        self.center = None

    def write(self, command):
        packet = (command+"\n").encode("ascii")
        if self.stream.write(packet) != len(packet):
            raise OSError("Short serial write")

    def line(self, command):
        self.write(command)
        end = time.monotonic()+3
        data = bytearray()
        while time.monotonic()<end and len(data)<512:
            data.extend(self.stream.read_until(b"\n", 512-len(data)))
            if data.endswith(b"\n"):
                if data.startswith(b"ERR"):
                    raise ValueError("Receiver rejected "+command.split()[0])
                return data.decode("ascii").strip()
        raise TimeoutError("Incomplete receiver reply")

    def connect(self):
        if sys.platform=="darwin" and self.stream.port.startswith(("/dev/cu.usb","/dev/tty.usb")):
            path = self.stream.port
            alias = path.replace("/cu.","/tty.") if "/cu." in path else path.replace("/tty.","/cu.")
            check = subprocess.run(["/usr/sbin/lsof","-t",path,alias],capture_output=True,timeout=3)
            if check.stdout or check.returncode!=1 or check.stderr:
                raise ValueError("USB port busy or unavailable. Close other clients first.")
        self.stream.open()
        try:
            time.sleep(.25)
            self.stream.reset_input_buffer()
            nonce = ("SYNC "+str(secrets.randbits(48))).encode()
            retry = 0.0
            end = time.monotonic()+3
            data = bytearray()
            while time.monotonic()<end and len(data)<65536:
                # The USB device can enumerate before the receiver starts.
                if time.monotonic() >= retry:
                    self.write(nonce.decode())
                    retry = time.monotonic()+.45
                data.extend(self.stream.read_until(b"\n", 512))
                if data.endswith(nonce+b"\n"):
                    break
            else:
                raise TimeoutError("No ESP-SDR SYNC. Check firmware and USB ownership.")
            match = re.fullmatch(r"C6SDR 6 burst (\d{3,6})", self.line("INFO"))
            if not match or self.line("TRANSPORT?") != "TRANSPORT USB 0":
                raise ValueError("Expected C6SDR protocol 6 on native USB")
            self.maximum = int(match[1])
            limits = self.line("LIMITS?")
            if not limits.startswith("LIMITS "):
                raise ValueError("Missing receiver limits")
            self.limits = json.loads(limits[7:])
            self.center = None
        except BaseException:
            self.stream.close()
            raise

    def close(self):
        if self.stream.is_open:
            try:
                self.write("RELEASE")
            finally:
                self.stream.close()

    def capture(self, mhz, rate, count, bits):
        settings(mhz, rate, count, bits, wide=True)
        if not self.stream.is_open:
            self.connect()
        try:
            if (count > self.maximum or rate*1000000 not in self.limits["rates"]
                    or bits not in self.limits["bits"]):
                raise ValueError("Unsupported capture settings")
            if mhz != self.center or time.monotonic()-self.last > 4:
                if self.line(f"FREQ {mhz}") != "OK":
                    raise ValueError("Tuning rejected")
                self.center = mhz
            stamp = utc()
            header = self.line(f"CAP{2*bits} {count} {RATES[rate]}")
            match = re.fullmatch(r"DATA (\d+) ([0-9a-fA-F]{8}) (\d+)", header)
            if not match or int(match[1]) != count:
                raise ValueError("Capture size mismatch")
            size = count*bits//4
            end = time.monotonic()+3
            data = bytearray()
            while len(data)<size and time.monotonic()<end:
                data.extend(self.stream.read(size-len(data)))
            if len(data)!=size or zlib.crc32(data)!=int(match[2], 16):
                raise ValueError("Incomplete or corrupt IQ burst")
            self.last = time.monotonic()
            return Burst(mhz, rate, bits, unpack(data, bits), "C6SDR", stamp)
        except BaseException:
            self.stream.close()
            raise


def ring_stats(row):
    if not isinstance(row,dict):
        raise ValueError("Invalid ring metadata")
    data = {k:row.get(k) for k in ("ring_us","probes","stalls","cursor")}
    if (any(type(v) is not int for v in data.values()) or
            not 0<data["ring_us"]<=10000000 or not 0<=data["cursor"]<16384 or
            not 0<=data["stalls"]<data["probes"]<=100000 or type(row.get("frozen")) is not bool):
        raise ValueError("Invalid ring telemetry")
    return dict(**data,frozen=row["frozen"])


def bank_stats(row):
    if not isinstance(row, dict):
        raise ValueError("Missing bank telemetry")
    a, b, length = (row.get(k) for k in ("start_index","next_index","handoff"))
    if (any(type(n) is not int for n in (a,b,length)) or not 0<=a<16384 or
            not 14000<=length<=15500 or (a+length)%16384 != b):
        raise ValueError("Discontinuous bank boundary")
    return dict(start_index=a, next_index=b, handoff=length)


def unified_capture(board, mhz, rate, count, bits, duration_ms=None, freeze_event=None, *, pair20=False, wide=False):
    """One protocol-1 job, with the caller retaining exclusive USB ownership."""
    settings(mhz,rate,count,bits,wide=wide,integrated=True)
    if count==DUAL and not pair20:
        raise ValueError("Dual capture requires pair20")
    if (not wide or duration_ms is not None) and mhz not in range(2412,2463,5):
        raise ValueError("Use Wi-Fi channel centers 2412 to 2462 MHz in 5 MHz steps")
    stamp = utc()
    data = bytearray()
    complete = False
    ring = duration_ms is not None
    params = dict(mhz=mhz,rate=rate,count=count)
    stats = banks = None
    if wide and not ring:
        params["wide"] = True
    if pair20:
        params["pair20"] = True
    stride = 5 if pair20 else 6  # bytes per two complex samples
    chunk = (112 if ring else 128) if pair20 else (96 if ring else 112)
    size = count//2*stride
    if ring:
        if type(duration_ms) is not int or not 100<=duration_ms<=8000 or count>8192:
            raise ValueError("Rolling IQ needs 100-8000 ms and at most 8192 samples")
        params.update(duration_ms=duration_ms,freeze_event=freeze_event)
    for row in board.run("sdr.ring" if ring else "sdr.iq",**params):
        if row["type"]=="done":
            complete = row["status"]=="complete"
        if row["type"]!="sample":
            continue
        if count==DUAL and not data:
            banks = bank_stats(row)
        if ring and not data:
            stats = ring_stats(row)
        part = bytes.fromhex(row["iq"])
        if (any(type(row.get(k)) is not int for k in ("mhz", "rate", "count", "offset", "crc")) or
                (row["mhz"],row["rate"],row["count"])!=(mhz,rate,count) or
                row.get("pair20", False) is not pair20 or row["offset"]*stride!=2*len(data) or
                len(part)!=min(chunk//2*stride,size-len(data)) or
                not part or (not pair20 and max(part[2::3])>15) or zlib.crc32(part)!=row["crc"]):
            raise ValueError("Invalid IQ chunk or CRC")
        data.extend(part)
    if not complete or len(data)!=size:
        raise ValueError("Incomplete IQ acquisition")
    if pair20:
        iq = unpack(data, 10)
        if bits == 8:
            iq = (np.floor(iq.real*128) + 1j*np.ceil(iq.imag*128))/128
        return Burst(mhz,rate,bits,iq,"RadioProbe",stamp,stats,banks)
    octets = np.frombuffer(data,dtype=np.uint8).reshape(-1,3).astype(np.int32)
    words = octets[:,0] | octets[:,1]<<8 | octets[:,2]<<16
    def component(shift):
        signed = (((words>>shift)&1023)^512)-512
        return (signed>>(10-bits)).astype(np.float32)/(1<<(bits-1))
    return Burst(mhz,rate,bits,component(0)-1j*component(10),"RadioProbe",stamp,stats)


def integrated_stream(board, mhz, duration_ms):
    """Retain every timed estimator readout, including late or bunched callbacks."""
    if (type(mhz) is not int or mhz not in range(2412,2463,5) or
            type(duration_ms) is not int or not 100<=duration_ms<=8000):
        raise ValueError("Invalid stream settings")
    goal = 4*duration_ms
    data = bytearray()
    complete = False
    stamp = utc()
    for row in board.run("sdr.stream",mhz=mhz,duration_ms=duration_ms):
        if row["type"]=="done":
            complete = row["status"]=="complete"
        if row["type"]!="sample":
            continue
        packet = bytes.fromhex(row["samples"])
        if (any(type(row.get(k)) is not int for k in ("mhz", "period_us", "offset", "crc")) or
                row["mhz"]!=mhz or row["period_us"]!=250 or row["offset"]*12!=len(data)
                or not packet or len(packet)!=min(24*12,goal*12-len(data))
                or row["crc"]!=zlib.crc32(packet)):
            raise ValueError("Damaged or missing estimator block")
        data.extend(packet)
    if len(data)!=goal*12 or not complete:
        raise ValueError("Incomplete estimator stream")
    samples = np.frombuffer(data,dtype="<i4").reshape(-1,3)
    t,i,q = samples.T
    delta = np.diff(t.astype(np.int64),prepend=0)
    if np.any(delta<0) or t[-1]<=0 or t[-1]>(duration_ms+2000)*1000:
        raise ValueError("Invalid estimator timestamps")
    if np.ptp(i)==0 and np.ptp(q)==0:
        raise ValueError("Estimator returned constant values")
    regular = abs(delta-250) <= 25
    edges = np.diff(np.r_[False, regular, False].astype(int))
    spans = np.flatnonzero(edges == -1) - np.flatnonzero(edges == 1)
    # Preserve the native signed sums. The timebase is the firmware clock,
    # not the PC arrival time and not an assertion of a uniform sample grid.
    return dict(mhz=mhz,stamp=stamp,elapsed=int(t[-1]),count=goal,
                rate=round(1e6*goal/t[-1],2),minimum=int(delta.min()),maximum=int(delta.max()),
                jitter99=round(float(np.percentile(abs(delta-250),99)),1),
                irregular=int(np.sum(abs(delta-250)>25)),saturated=int(np.sum(delta>=410)),
                regular_count=int(regular.sum()), longest_regular=int(max(spans, default=0)),
                rows=samples.tolist())


def frame_stats(row, count):
    visits = (count*10+48+11199)//11200
    fields = {k: row.get(k) for k in ("visits", "source", "worst")}
    if (any(type(v) is not int for v in fields.values()) or
            fields["visits"] != visits or abs(fields["source"]-visits*11200)>48 or
            not 0 < fields["worst"] < 111800):
        raise ValueError("Invalid frame rotation")
    return fields


def frame_capture(board, mhz, count=32000):
    """Capture non-overlapping ten-input sums, optionally requantized."""
    if type(count) is not int or count not in (16000,32000) or type(mhz) is not int or not 1960<=mhz<=2670:
        raise ValueError("Invalid frame capture")
    width = 64000//count
    data = bytearray()
    stamp = utc()
    stats = None
    complete = False
    params = dict(mhz=mhz,rate=16,count=count,decimate=10)
    for row in board.run("sdr.iq",wide=True,**params):
        if row["type"]=="done":
            complete = row["status"]=="complete"
        if row["type"]!="sample":
            continue
        current = frame_stats(row,count)
        part = bytes.fromhex(row["iq"])
        expected = dict(params,seq=len(data)//288,offset=len(data)//width,crc=zlib.crc32(part))
        if (complete or (stats and stats!=current) or len(data)>=64000 or
                len(part)!=min(288,64000-len(data)) or
                any(type(row.get(k)) is not int or row[k]!=v for k,v in expected.items())):
            raise ValueError("Invalid frame IQ chunk")
        stats = current
        data.extend(part)
    if not complete or len(data)!=64000:
        raise ValueError("Incomplete frame")
    lanes = np.frombuffer(data,"<u2" if width==4 else "u1").astype(np.float32)
    if width==4 and lanes.max()>10230:
        raise ValueError("Invalid frame sum")
    lanes = (lanes-5120)/8192 if width==4 else (lanes-128)/128
    return Burst(mhz,1.6,14 if width==4 else 8,lanes[::2]-1j*lanes[1::2],
                 "RadioProbe",stamp,frame=stats)
