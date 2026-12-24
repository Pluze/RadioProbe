"""Explicit Wi-Fi surveys and time-aligned board/host TCP observations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
import socket
import time


def network(frame):
    raw = frame.get("ssid_hex")
    mode = frame.get("auth_mode")
    if (not isinstance(raw, str) or not re.fullmatch(r"(?:[0-9a-f]{2}){0,32}", raw)
            or type(mode) is not int or mode < 0 or frame.get("open") is not (mode == 0)):
        raise ValueError("Invalid network description")
    return dict(frame, ssid=bytes.fromhex(raw).decode("utf-8", "replace"))


def tcp(address):
    start = time.monotonic()
    try:
        with socket.create_connection((address, 443), timeout=1.2):
            return round((time.monotonic() - start)*1000)
    except OSError:
        return -1


def classify(board, host):
    # Failed handshakes are observations, never proof of the cause.
    if host is None:
        return "unpaired"
    if board == host == [-1, -1]:
        return "both_failed"
    if board == [-1, -1]:
        return "probe_failed"
    if host == [-1, -1]:
        return "host_failed"
    return "partial" if -1 in board + host else "ok"


def compare(board, ssid_hex, samples, stop=None):
    """Schedule host probes independently. A stalled host must never delay USB reads."""
    if not isinstance(ssid_hex, str) or not re.fullmatch(r"(?:[0-9a-f]{2}){1,32}", ssid_hex):
        raise ValueError("Invalid SSID encoding")
    if 0 in bytes.fromhex(ssid_hex) or type(samples) is not int or not 1 <= samples <= 240:
        raise ValueError("Invalid Wi-Fi target or round count")
    start = time.monotonic()
    info, = board.run("system.info")
    finish = time.monotonic()
    if "wifi.check" not in info["capabilities"]:
        raise ValueError("This board lacks wifi.check")
    if finish - start > .5:
        raise TimeoutError("Clock handshake too slow. Retry with an idle port.")
    anchor = (start + finish)/2
    epoch = time.time() - finish
    pending = []
    counts = {}
    # Each endpoint has a separate worker. Jobs only target the two fixed IPs.
    with ThreadPoolExecutor(max_workers=2) as pool:
        def collect(when):
            first = pool.submit(tcp, "1.1.1.1")
            second = pool.submit(tcp, "8.8.8.8")
            pending.append((when, first, second))

        def tick():
            now = time.monotonic()
            if not pending or (now - pending[-1][0] >= 1.25 and
                               all(f.done() for f in pending[-1][1:])):
                collect(now)

        used = set()
        rows = []
        for frame in board.run("wifi.check", ssid_hex=ssid_hex, samples=samples,
                               on_poll=tick, stop_event=stop):
            if frame["type"] != "sample":
                continue
            delta = (frame["t_ms"] - info["uptime_ms"]) % (1 << 32)
            when = anchor + delta/1000
            if when > time.monotonic() + .5 or (rows and when <= rows[-1][0]):
                raise ValueError("Unexpected board clock")
            rows.append((when, frame))
            yield dict(kind="progress", completed=len(rows), total=samples)
        after, = board.run("system.info")
        if info["boot"] != after["boot"] or info["elf_sha256"] != after["elf_sha256"]:
            raise RuntimeError("Board restarted during measurement")
    for when, frame in rows:
        candidates = [(abs(t - when), i) for i, (t, *_) in enumerate(pending)
                      if i not in used and abs(t - when) <= .9]
        host = skew = None
        if candidates:
            _, i = min(candidates)
            used.add(i)
            t, first, second = pending[i]
            host = [first.result(), second.result()]
            skew = round((t - when)*1000)
        probe = [frame["tcp1_ms"], frame["tcp2_ms"]]
        if any(type(ms) is not int or ms < -1 for ms in probe):
            raise ValueError("Invalid TCP sample")
        outcome = classify(probe, host)
        counts[outcome] = counts.get(outcome, 0) + 1
        yield dict(kind="round", utc=datetime.fromtimestamp(epoch + when, timezone.utc).isoformat(),
                   seq=frame["seq"], channel=frame["channel"], rssi_dbm=frame["rssi_dbm"],
                   probe_ms=probe, host_ms=host, skew_ms=skew, outcome=outcome,
                   span_ms=frame.get("span_ms"), tcp2_offset_ms=frame.get("tcp2_offset_ms"))
    yield dict(kind="summary", rounds=len(rows), counts=counts,
               clock_rtt_ms=round((finish-start)*1000))


def experiment(studio, action, data):
    """Serve an explicit local request under the shared Studio ownership lock."""
    from . import Device
    with studio.lock:
        if action == "stop":
            if studio.radio in ("wifi.list", "wifi.compare", "wifi.sense"):
                studio.cancel_radio.set()
                return {"requested": True}
            return {"requested": False}
        if action not in ("list", "compare", "sense"):
            raise ValueError("Unknown Wi-Fi action")
        if studio.radio or studio.monitor.active or studio.status == "running":
            raise ValueError("USB busy. Stop the other experiment first.")
        studio.radio = "wifi." + action
        studio.cancel_radio.clear()
    try:
        with Device(studio.port) as board:
            if action == "sense":
                from .sensing import capture
                return {"sensing": capture(board, data.get("ssid_hex"), studio.cancel_radio)}
            if action == "list":
                info, = board.run("system.info")
                if "wifi.list" not in info["capabilities"]:
                    raise ValueError("Firmware lacks wifi.list")
                return {"networks": [f for f in board.run("wifi.list", stop_event=studio.cancel_radio)
                                     if f["type"] == "sample"]}
            rows = [r for r in compare(board, data.get("ssid_hex"), data.get("samples"),
                                       studio.cancel_radio) if r["kind"] != "progress"]
            return {"rounds": rows[:-1], "summary": rows[-1]}
    except RuntimeError as exc:
        if studio.cancel_radio.is_set() and "cancelled" in str(exc):
            return {"cancelled": True}
        raise ValueError(str(exc)) from exc
    finally:
        with studio.lock:
            studio.radio = ""
