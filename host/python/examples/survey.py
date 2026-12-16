"""Run a Wi-Fi and BLE survey on PORT and print JSON lines."""
import json
import sys
from radioprobe import Device

with Device(sys.argv[1]) as board:
    for op in ("system.info", "wifi.scan", "ble.observe"):
        for frame in board.run(op):
            print(json.dumps(frame))
