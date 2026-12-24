"""Explicit Wi-Fi surveys and time-aligned board/host TCP observations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from math import ceil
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


def _timed_tcp(address):
    # Timestamp inside the worker. A queue timestamp can precede a socket
    # attempt by the entire pairing tolerance when the host is under load.
    start = time.monotonic()
    return start, tcp(address)


def _match(when, attempts):
    """Consume the nearest eligible pair. The board tests its targets in series."""
    candidates = []
    for i, pair in enumerate(attempts):
        a, b = pair[0][0], pair[1][0]
        # Round at clock resolution so the inclusive 900 ms limit survives
        # subtraction of large floating-point monotonic timestamps.
        span = max(when, a, b) - min(when, a, b)
        if round(span * 1_000_000_000) <= 900_000_000:
            candidates.append((abs(min(a, b)-when), i))
    if not candidates:
        return None, None
    _, index = min(candidates)
    pair = attempts.pop(index)
    return [ms for start, ms in pair], [round((start-when)*1000) for start, ms in pair]


def _latency(values):
    ok = sorted(ms for ms in values if ms >= 0)
    return dict(success=len(ok), failed=len(values)-len(ok),
                p50_ms=ok[ceil(.50*len(ok))-1] if ok else None,
                p95_ms=ok[ceil(.95*len(ok))-1] if ok else None)


def comparison_stats(rows):
    """Only paired rounds share a denominator for host and probe latency."""
    paired = [r for r in rows if r["host_ms"] is not None]
    offsets = [abs(ms) for r in paired for ms in r["host_offsets_ms"]]
    stats = dict(paired=len(paired), max_abs_offset_ms=max(offsets, default=None))
    for key in ("probe", "host"):
        stats[key] = [_latency([r[key+"_ms"][i] for r in paired]) for i in range(2)]
    return stats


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


def gateway_fields(frame):
    """An unavailable measurement is neither a timeout nor a zero-ms reply."""
    ms, lead = frame.get("gateway_ms"), frame.get("gateway_lead_ms")
    if ("gateway_ms" not in frame or type(lead) is not int or lead < 0 or
            (ms is not None and (type(ms) is not int or not -1 <= ms <= lead))):
        raise ValueError("Invalid gateway measurement")
    result = dict(gateway_ms=ms, gateway_lead_ms=lead)
    if "arp_ms" in frame or "round_ms" in frame:
        arp, duration = frame.get("arp_ms"), frame.get("round_ms")
        if ("arp_ms" not in frame or type(duration) is not int or duration < max(400, lead)
                or (arp is not None and (type(arp) is not int or not -1 <= arp < 400))):
            raise ValueError("Invalid ARP measurement")
        result.update(arp_ms=arp, round_ms=duration)
    return result


def recovered_runs(rounds):
    """Bound full failures with success, allowing one partially connected edge."""
    result = []
    first = None
    for i, row in enumerate(rounds):
        if row["outcome"] == "both_failed":
            if first is None:
                first = i
            continue
        if first is None:
            continue
        start, first = first, None
        before = start - 1
        if before >= 0 and rounds[before]["outcome"] == "partial":
            before -= 1
        after = i + int(row["outcome"] == "partial")
        if (before < 0 or after >= len(rounds) or rounds[before]["outcome"] != "ok"
                or rounds[after]["outcome"] != "ok"):
            continue
        window = rounds[before:after+1]
        times = [datetime.fromisoformat(x["utc"]) for x in window]
        if any(b["seq"] != a["seq"]+1 or not 0 < (times[j+1]-times[j]).total_seconds() <= 5
               for j, (a, b) in enumerate(zip(window, window[1:]))):
            continue
        result.append(dict(prior_utc=window[0]["utc"], first_utc=rounds[start]["utc"],
                           last_utc=rounds[i-1]["utc"], rounds=i-start,
                           partial_edges=len(window)-(i-start)-2, recovery_utc=window[-1]["utc"]))
    return result


def compare(board, ssid_hex, samples, stop=None, *, gateway=False, channel=None):
    """Schedule host probes independently. A stalled host must never delay USB reads."""
    if not isinstance(ssid_hex, str) or not re.fullmatch(r"(?:[0-9a-f]{2}){1,32}", ssid_hex):
        raise ValueError("Invalid SSID encoding")
    if 0 in bytes.fromhex(ssid_hex) or type(samples) is not int or not 1 <= samples <= 240:
        raise ValueError("Invalid Wi-Fi target or round count")
    if type(gateway) is not bool:
        raise ValueError("Gateway selection must be boolean")
    if channel is not None and (not gateway or type(channel) is not int or not 1 <= channel <= 14):
        raise ValueError("A probe channel requires wifi.path and a channel from 1 to 14")
    options = {} if channel is None else dict(channel=channel)
    operation = "wifi.path" if gateway else "wifi.check"
    start = time.monotonic()
    info, = board.run("system.info")
    finish = time.monotonic()
    if operation not in info["capabilities"]:
        raise ValueError(f"This board lacks {operation}")
    if finish - start > .5:
        raise TimeoutError("Clock handshake too slow. Retry with an idle port.")
    anchor = (start + finish)/2
    epoch = time.time() - finish
    pending = []
    counts = {}
    # Each endpoint has a separate worker. Jobs only target the two fixed IPs.
    with ThreadPoolExecutor(max_workers=2) as pool:
        def collect(when):
            first = pool.submit(_timed_tcp, "1.1.1.1")
            second = pool.submit(_timed_tcp, "8.8.8.8")
            pending.append((when, first, second))

        def tick():
            now = time.monotonic()
            if not pending or (now - pending[-1][0] >= 1.25 and
                               all(f.done() for f in pending[-1][1:])):
                collect(now)

        rows = []
        for frame in board.run(operation, ssid_hex=ssid_hex, samples=samples,
                               on_poll=tick, stop_event=stop, **options):
            if frame["type"] != "sample":
                continue
            if channel is not None and frame.get("channel") != channel:
                raise ValueError("Unexpected probe channel")
            delta = (frame["t_ms"] - info["uptime_ms"]) % (1 << 32)
            when = anchor + delta/1000
            if when > time.monotonic() + .5 or (rows and when <= rows[-1][0]):
                raise ValueError("Unexpected board clock")
            rows.append((when, frame))
            yield dict(kind="progress", completed=len(rows), total=samples)
        after, = board.run("system.info")
        if info["boot"] != after["boot"] or info["elf_sha256"] != after["elf_sha256"]:
            raise RuntimeError("Board restarted during measurement")
    attempts = [(first.result(), second.result()) for _, first, second in pending]
    report = []
    echoes = dict(reply=0, no_reply=0, unavailable=0)
    by_outcome = {}
    for when, frame in rows:
        host, offsets = _match(when, attempts)
        skew = min(offsets) if offsets else None
        probe = [frame["tcp1_ms"], frame["tcp2_ms"]]
        if any(type(ms) is not int or ms < -1 for ms in probe):
            raise ValueError("Invalid TCP sample")
        outcome = classify(probe, host)
        counts[outcome] = counts.get(outcome, 0) + 1
        extra = gateway_fields(frame) if gateway else {}
        if gateway:
            ms = extra["gateway_ms"]
            label = "unavailable" if ms is None else "no_reply" if ms == -1 else "reply"
            echoes[label] += 1
            by_outcome.setdefault(outcome, dict.fromkeys(echoes, 0))[label] += 1
        row = dict(kind="round", utc=datetime.fromtimestamp(epoch + when, timezone.utc).isoformat(),
                   seq=frame["seq"], channel=frame["channel"], rssi_dbm=frame["rssi_dbm"],
                   probe_ms=probe, host_ms=host, skew_ms=skew, outcome=outcome,
                   host_offsets_ms=offsets,
                   span_ms=frame.get("span_ms"), tcp2_offset_ms=frame.get("tcp2_offset_ms"),
                   **extra)
        report.append(row)
        yield row
    summary = dict(kind="summary", rounds=len(rows), counts=counts,
                   clock_rtt_ms=round((finish-start)*1000), recovered_runs=recovered_runs(report))
    summary["comparison"] = comparison_stats(report)
    if gateway:
        summary["gateway"] = echoes
        summary["gateway_by_outcome"] = by_outcome
    yield summary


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
                                       studio.cancel_radio, gateway=data.get("gateway", False),
                                       channel=data.get("channel"))
                    if r["kind"] != "progress"]
            return {"rounds": rows[:-1], "summary": rows[-1]}
    except RuntimeError as exc:
        if studio.cancel_radio.is_set() and "cancelled" in str(exc):
            return {"cancelled": True}
        raise ValueError(str(exc)) from exc
    finally:
        with studio.lock:
            studio.radio = ""
