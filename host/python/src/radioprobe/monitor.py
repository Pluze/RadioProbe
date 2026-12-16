"""Compare complete 16-channel energy surveys and journal changes on the host."""
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
import json


def fingerprint(frames):
    rows = frames[1:-1]
    if (len(rows) != 32 or frames[0]["type"] != "accepted" or
            frames[-1].get("status") != "complete" or any(
                r["type"] != "sample" or r["seq"] != i or r["first_channel"] != 11 or
                r["dwell_us"] != 2048 or len(r["power_dbm"]) != 16 or
                any(type(v) is not int or not -128 <= v <= 127 for v in r["power_dbm"])
                for i, r in enumerate(rows))):
        raise ValueError("Incomplete energy survey")
    columns = list(zip(*(r["power_dbm"] for r in rows)))
    return dict(median_dbm=[median(c) for c in columns],
                hits=[sum(v >= -75 for v in c) for c in columns],
                peak_dbm=[max(c) for c in columns],
                t_ms=rows[0]["t_ms"], captured_utc=datetime.now(timezone.utc).isoformat())


def compare(base, current):
    delta = [v-b for v, b in zip(current["median_dbm"], base["median_dbm"])]
    hits = [v-b for v, b in zip(current["hits"], base["hits"])]
    changed = [11+i for i in range(16) if abs(delta[i]) >= 10 or abs(hits[i]) >= 8]
    return dict(delta_db=delta, delta_hits=hits, changed_channels=changed)


def monitor(board, cycles, path=None):
    if cycles < 2:
        raise ValueError("At least two cycles required")
    info, = board.run("system.info")
    if "rf.energy" not in info["capabilities"]:
        raise ValueError("Missing rf.energy")
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).touch(exist_ok=False)
    for i in range(cycles):
        current = fingerprint(list(board.run("rf.energy")))
        check, = board.run("system.info")
        if any(info[k] != check[k] for k in ("boot", "elf_sha256")):
            raise RuntimeError("Board restarted during monitoring")
        if not i:
            baseline = current
        record = dict(cycle=i+1, boot=info["boot"], elf_sha256=info["elf_sha256"],
                      **current, **compare(baseline, current))
        if path:
            with open(path, "a", encoding="utf-8") as log:
                print(json.dumps(record), file=log)
        yield record
