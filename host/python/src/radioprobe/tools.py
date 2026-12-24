"""Single-operation controls for the local Studio."""
import re

from . import Device
from .advertising import decode_sample
from .monitor import monitor

OPERATIONS = {
    "Board": ("system.info",),
    "Radio": ("rf.energy", "rf.watch", "rf.compare", "wpan.frames"),
    "Wi-Fi": ("wifi.scan", "wifi.csi", "wifi.activity"),
    "Bluetooth": ("ble.observe", "ble.scan", "ble.raw", "ble.ext", "ble.trend", "gatt.read"),
    "Temperature demo": ("sensor.start", "sensor.stop"),
}


def measure(studio, data):
    op = data.get("operation")
    if not any(op in group for group in OPERATIONS.values()):
        raise ValueError("Unknown tool")
    params = {}
    if op == "gatt.read":
        tag, profile = data.get("tag"), data.get("profile")
        if not isinstance(tag, str) or not re.fullmatch("[0-9a-f]{12}", tag) or profile not in ("model", "fixture"):
            raise ValueError("Select a valid tag and profile")
        params.update(tag=tag, profile=profile)
    if set(data) != {"operation", *params}:
        raise ValueError("Unexpected tool fields")
    with studio.lock:
        if studio.radio or studio.status == "running" or studio.monitor.active:
            raise ValueError("USB busy. Stop the other experiment first.")
        studio.radio = "tools"
        studio.cancel_radio.clear()
    try:
        with Device(studio.port) as board:
            if op == "rf.compare":
                rows = list(monitor(board, 2))
            else:
                info, = board.run("system.info")
                if op == "system.info":
                    rows = [info]
                else:
                    if op not in info["capabilities"]:
                        raise ValueError("Unsupported operation on this firmware")
                    rows = [decode_sample(op, row) for row in board.run(
                        op, stop_event=studio.cancel_radio, **params)]
            return {"operation": op, "frames": rows}
    except RuntimeError as exc:
        raise ValueError(str(exc)) from exc
    finally:
        with studio.lock:
            studio.radio = ""
