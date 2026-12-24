"""Parse public BLE advertising structures, retaining unknown fields as hex."""
from uuid import UUID


_UUID_LIST = {2: 2, 3: 2, 4: 4, 5: 4, 6: 16, 7: 16, 0x14: 2, 0x15: 16, 0x1f: 4}
_SERVICE_DATA = {0x16: 2, 0x20: 4, 0x21: 16}


def _uuid(data):
    return str(UUID(bytes=data[::-1])) if len(data) == 16 else data[::-1].hex()


def decode_ad(hex_bytes, *, extended=False):
    """Decode one AD or scan response. A malformed field cannot consume the next packet."""
    data = bytes.fromhex(hex_bytes)
    if len(data) > (251 if extended else 31):
        raise ValueError("Advertising field too long for report type")
    fields = []
    while data and data[0]:
        size = data[0]
        if size >= len(data):
            fields.append({"malformed": True, "hex": data.hex()})
            break
        kind, raw, data = data[1], data[2:size+1], data[size+1:]
        field = {"type": kind, "hex": raw.hex()}
        if kind in (8, 9):
            field["name"] = raw.decode("utf-8", "replace")
        elif kind in _UUID_LIST:
            width = _UUID_LIST[kind]
            field["uuids"] = [_uuid(raw[i:i+width]) for i in range(0, len(raw)-width+1, width)]
            if len(raw) % width:
                field["malformed"] = True
        elif kind in _SERVICE_DATA:
            width = _SERVICE_DATA[kind]
            if len(raw) >= width:
                field["service_uuid"] = _uuid(raw[:width])
            else:
                field["malformed"] = True
        elif kind in (0xff, 0x19):
            if len(raw) >= 2:
                field["company_id" if kind == 0xff else "appearance"] = int.from_bytes(raw[:2], "little")
            else:
                field["malformed"] = True
        elif kind == 10 and len(raw) == 1:
            field["tx_dbm"] = int.from_bytes(raw, "little", signed=True)
        fields.append(field)
    return fields


def decode_sample(op, frame):
    """Add human-readable BLE fields without discarding wire bytes."""
    if op == "ble.scan" and frame.get("type") == "sample":
        frame["name"] = bytes.fromhex(frame["name_hex"]).decode("utf-8", "replace")
    if op == "ble.raw" and frame.get("type") == "sample":
        frame["advertising"] = decode_ad(frame["adv_hex"])
        frame["response"] = decode_ad(frame["rsp_hex"])
    if op == "ble.ext" and frame.get("type") == "sample" and frame["data_status"] == 0:
        frame["fields"] = decode_ad(frame["data_hex"], extended=True)
    if op == "gatt.read" and frame.get("type") == "sample":
        frame["value"] = bytes.fromhex(frame["value_hex"]).decode("utf-8", "replace")
    return frame
