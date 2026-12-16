"""Read only the dedicated RadioProbe fixture advertised by the test Mac."""
import sys
from radioprobe import Device
from radioprobe.advertising import decode_ad

with Device(sys.argv[1]) as board:
    info, = board.run("system.info")
    assert {"ble.ext","gatt.read"} <= set(info["capabilities"])
    tags = set()
    for row in board.run("ble.ext"):
        if row["type"] != "sample" or not row["connectable"] or row["data_status"]:
            continue
        for item in decode_ad(row["data_hex"], extended=True):
            if "5b67a930-67be-44a5-925e-e76b3331ed01" in item.get("uuids", []):
                tags.add(row["tag"])
    if len(tags) != 1:
        raise RuntimeError(f"Expected one fixture, found {len(tags)}")
    response = list(board.run("gatt.read", tag=tags.pop(), profile="fixture"))
    assert bytes.fromhex(response[1]["value_hex"]) == b"RadioProbe-OK"
    assert next(board.run("system.info"))["boot"] == info["boot"]
    print("PASS read-only fixture and boot continuity")
