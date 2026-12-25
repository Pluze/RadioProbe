"""Align two fixed host TCP probes to consecutive one-second board rounds."""
from concurrent.futures import ThreadPoolExecutor
import socket
import time


def _connect(target, deadline):
    # Bound timer coalescing on background workers without busy waiting.
    while (remaining := deadline-time.monotonic()) > 0:
        time.sleep(remaining * .7 if remaining > .04 else min(.005, remaining))
    start = time.monotonic()
    try:
        with socket.create_connection((target, 443), timeout=0.45):
            elapsed = round((time.monotonic()-start)*1000)
    except (TimeoutError, ConnectionError):
        elapsed = -1
    except OSError:
        elapsed = None
    return start, elapsed


def watch(board, ssid_hex, samples=240, *, stop_event=None, tcp_every=1):
    """First sample establishes phase. Skip pairing on gaps or excessive skew."""
    if type(tcp_every) is not int or not 0 <= tcp_every <= 60:
        raise ValueError("tcp_every must be an integer from 0 to 60")
    info, = board.run("system.info")
    if info.get("path_arp_hz") != 1:
        raise RuntimeError("Firmware lacks 1 Hz ARP")
    if samples > info.get("path_max_samples", 240):
        raise ValueError("Firmware does not support this path duration")
    extra = {}
    if tcp_every != 1:
        if info.get("path_tcp_every") is not True:
            raise RuntimeError("Firmware lacks TCP scheduling")
        extra["tcp_every"] = tcp_every
    pending = []
    with ThreadPoolExecutor(2) as pool:
        for frame in board.run("wifi.path", ssid_hex=ssid_hex, samples=samples,
                               arp_1hz=True, stop_event=stop_event, **extra):
            if frame["type"] != "sample":
                yield frame
                continue
            now = time.monotonic()
            start = now - frame["round_ms"]/1000
            epoch = time.time() - frame["round_ms"]/1000
            last = pending
            pending = []
            skipped = not tcp_every or frame["seq"] % tcp_every != 0
            if skipped != (frame.get("tcp_skipped") is True):
                raise RuntimeError("Probe TCP schedule mismatch")
            if (tcp_every and (frame["seq"]+1) % tcp_every == 0 and
                    frame["seq"]+1 < samples and start+1 > now):
                pending = [pool.submit(_connect, ip, start+1)
                           for ip in ("1.1.1.1", "8.8.8.8")]
            host = [f.result() for f in last]
            skew = [round((t-start)*1000) for t, _ in host]
            raw = [v for _, v in host]
            reason = ("skipped" if skipped else "calibration" if not frame["seq"] else
                      "missed_deadline" if len(host) != 2 else
                      "skew" if max(map(abs, skew)) > 100 else
                      "unavailable" if None in raw else "paired")
            yield dict(frame, epoch=epoch, boot=info["boot"], skew_ms=skew,
                       host_raw_ms=raw, pairing=reason,
                       host_ms=raw if reason == "paired" else None)


def summarize(rows, origin, period=309, window=20):
    """Score a preselected phase. Missing observations never count as failures."""
    if not 0 < 2*window < period:
        raise ValueError("Invalid phase window")
    counts = {key: dict(samples=0, failed=0) for key in ("inside", "outside")}
    evidence = {key: dict(reply=0, timeout=0, missing=0)
                for key in ("joint_failure", "joint_success", "mixed")}
    events = []
    previous = None
    valid = total = skipped = 0
    gateway_events = []
    prior = None
    for row in rows:
        if row.get("type") != "sample":
            prior = previous = None
            continue
        total += 1
        # Gateway evidence remains meaningful even without paired host TCP.
        if row.get("arp_ms") == -1:
            if (prior is None or prior["boot"] != row["boot"] or
                    prior["seq"]+1 != row["seq"] or not 0 < row["epoch"]-prior["epoch"] < 1.5):
                gateway_events.append(dict(first=row["epoch"], samples=0, echo_timeouts=0))
            event = gateway_events[-1]
            event["last"] = row["epoch"]
            event["samples"] += 1
            event["echo_timeouts"] += int(row.get("gateway_ms") == -1)
            prior = row
        else:
            prior = None
        if row.get("tcp_skipped") is True:
            skipped += 1
            previous = None
            continue
        host = row.get("host_ms")
        board = [row["tcp1_ms"], row["tcp2_ms"]]
        if not host or len(host) != 2 or None in host+board:
            previous = None
            continue
        valid += 1
        t = row["epoch"]
        inside = abs((t-origin+period/2) % period - period/2) <= window
        bucket = counts["inside" if inside else "outside"]
        bucket["samples"] += 1
        failed = host == board == [-1, -1]
        success = min(host+board) >= 0
        bucket["failed"] += int(failed)
        group = "joint_failure" if failed else "joint_success" if success else "mixed"
        arp = row["arp_ms"]
        evidence[group]["missing" if arp is None else "timeout" if arp == -1 else "reply"] += 1
        continuous = (previous is not None and previous["boot"] == row["boot"]
                      and previous["seq"]+1 == row["seq"] and 0 < t-previous["epoch"] < 1.5)
        if failed:
            if not continuous or previous["host_ms"] != [-1, -1] or any(
                    previous[k] != -1 for k in ("tcp1_ms", "tcp2_ms")):
                events.append(dict(first=t, last=t, samples=0, arp_timeouts=0,
                                   echo_timeouts=0, predicted=inside,
                                   observed_onset=bool(continuous and
                                       min(previous["host_ms"]+[previous["tcp1_ms"],
                                           previous["tcp2_ms"]]) >= 0)))
            e = events[-1]
            e["last"] = t
            e["samples"] += 1
            e["arp_timeouts"] += int(arp == -1)
            e["echo_timeouts"] += int(row["gateway_ms"] == -1)
        previous = row
    return dict(total=total, paired=valid, tcp_skipped=skipped, gateway_segments=gateway_events, period=period, origin=origin,
                window=window, phase=counts, arp=evidence, segments=events)
