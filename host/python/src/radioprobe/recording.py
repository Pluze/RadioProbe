"""Single-owner experiments and resumable local recordings."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from threading import Event, Lock, Thread
import time

from . import Device
from .presence import Monitor
from .signals import ChannelState, Spectrum, Trigger, proximity

MODES = ("rf.energy", "ble.trend", "wifi.csi", "wifi.activity", "wpan.frames", "system.info")
RUN = re.compile(r"[0-9]{8}T[0-9]{12}Z")


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


class Studio:
    def __init__(self, port, folder):
        self.port, self.folder = port, Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock, self.stop = Lock(), Event()
        self.status, self.current, self.phase = "idle", "", ""
        self.radio, self.cancel_radio = "", Event()
        self.boot = None
        self.monitor = Monitor(self)

    def files(self):
        return sorted((p.stem for p in self.folder.glob("*.jsonl")
                       if RUN.fullmatch(p.stem) and not p.is_symlink()), reverse=True)

    def start(self, modes, cycles=1, pause=0, threshold=-50):
        if (not isinstance(modes, list) or not 1 <= len(modes) <= len(MODES)
                or any(m not in MODES for m in modes) or len(set(modes)) != len(modes)
                or any(type(x) is not int for x in (cycles, pause, threshold))
                or not 1 <= cycles <= 3600 or not 0 <= pause <= 3600 or not -99 <= threshold <= -10):
            raise ValueError("Invalid passive schedule")
        with self.lock:
            if self.status == "running" or self.monitor.active or self.radio:
                raise ValueError("Another experiment owns the port")
            previous = self.current
            self.current = stamp()
            self.status, self.phase = "running", "Opening USB"
            self.stop.clear()
            try:
                Thread(target=self.acquire, args=(tuple(modes), cycles, pause, threshold), daemon=True).start()
            except RuntimeError as exc:
                self.current, self.status, self.phase = previous, "error", ""
                raise ValueError("Cannot start recording worker") from exc
            return self.current

    def request_stop(self, name=None):
        with self.lock:
            if name is not None and name != self.current:
                raise ValueError("The active recording changed")
            self.stop.set()
            return self.status == "running"

    def acquire(self, modes, cycles, pause, threshold):
        clock = time.monotonic()
        result = "error"
        try:
            with (self.folder / (self.current+".jsonl")).open("x", encoding="utf8") as stream:
                def write(kind, **data):
                    row = dict(kind=kind, ms=round((time.monotonic()-clock)*1000), **data)
                    print(json.dumps(row, allow_nan=False, separators=(",", ":")), file=stream, flush=True)
                    return row

                write("plan", utc=datetime.now(timezone.utc).isoformat(), modes=modes, cycles=cycles,
                      pause=pause, threshold=threshold)
                trigger = Trigger(threshold)
                try:
                    with Device(self.port) as board:
                        info, = board.run("system.info")
                        write("health", **info)
                        if self.boot is not None and info["boot"] != self.boot:
                            write("restart", previous=self.boot, boot=info["boot"])
                        self.boot = info["boot"]
                        if not set(modes) <= set(info["capabilities"]+["system.info"]):
                            raise ValueError("Firmware missing selected capability")
                        spec, csi = Spectrum(), ChannelState()
                        for cycle in range(cycles):
                            for mode in modes:
                                if self.stop.is_set():
                                    break
                                self.phase = f"{cycle+1}/{cycles}   {mode}"
                                if mode != "rf.energy":
                                    clip = trigger.finish()
                                    if clip:
                                        write("clip", **clip)
                                if mode != "system.info":
                                    write("job", mode=mode, cycle=cycle+1)
                                    self.job(board, mode, write, spec, trigger, csi)
                                check, = board.run("system.info")
                                write("health", **check)
                                if check["boot"] != self.boot or check["elf_sha256"] != info["elf_sha256"]:
                                    write("restart", previous=self.boot, boot=check["boot"])
                                    raise RuntimeError("Board changed during experiment")
                            if self.stop.is_set():
                                break
                            if cycle+1 < cycles and pause:
                                self.phase = "Waiting for next cycle"
                                if self.stop.wait(pause):
                                    break
                        result = "stopped" if self.stop.is_set() else "complete"
                except Exception as exc:
                    result = "error"
                    write("error", message=str(exc)[:240])
                clip = trigger.finish()
                if clip:
                    write("clip", **clip)
                write("end", status=result)
        except OSError as exc:
            result = "Disk error: "+str(exc)
        finally:
            with self.lock:
                self.phase, self.status = "", result

    @staticmethod
    def job(board, mode, write, spec, trigger, csi):
        frames = []
        for frame in board.run(mode):
            frames.append(frame)
            if frame["type"] != "sample":
                continue
            if mode == "rf.energy":
                row = write("rf", **frame)
                clip = trigger.push(row)
                if clip:
                    write("clip", **clip)
            elif mode == "wifi.csi":
                write("csi", **frame, **csi.measure(frame))
        if frames[-1].get("status") != "complete":
            raise RuntimeError("Job missing completion")
        rows = frames[1:-1]
        if mode == "rf.energy":
            write("summary", **spec.measure(frames))
        elif mode == "ble.trend":
            for row in rows:
                row.update(proximity(row["peaks_dbm"]))
            write("ble", rows=sorted(rows, key=lambda r: r["reports"], reverse=True),
                  dropped=frames[-1]["dropped"])
        elif mode in ("wifi.activity", "wpan.frames"):
            write(mode, rows=rows)
        write("done", mode=mode)

    def read(self, name, offset):
        if not name:
            return [], 0, False
        if not RUN.fullmatch(name) or offset < 0:
            raise ValueError("Invalid recording")
        path = self.folder/(name+".jsonl")
        if path.is_symlink():
            raise ValueError("Unavailable recording")
        rows = []
        with path.open("rb") as f:
            if offset > f.seek(0, 2):
                raise ValueError("Recording was truncated. Reload the recording.")
            f.seek(offset)
            for _ in range(1024):
                line = f.readline()
                if not line.endswith(b"\n"):
                    break
                rows.append(json.loads(line))
                offset += len(line)
            more = bool(f.peek(1)) and len(rows) == 1024
        return rows, offset, more
