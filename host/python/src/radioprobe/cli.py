import argparse
import json
import sys

from serial import SerialException
from . import Device
from .connectivity import compare
from .monitor import monitor
from .advertising import decode_ad


def main():
    parser = argparse.ArgumentParser(description="RadioProbe USB console")
    parser.add_argument("--port", required=True)
    parser.add_argument("operations", nargs="+", help="operations to execute in order")
    parser.add_argument("--tag", help="Recent connectable ble.ext tag of your own device")
    parser.add_argument("--profile", choices=["model", "fixture"], default="model")
    parser.add_argument("--cycles", type=int, default=1200, help="Total windows for rf.log")
    parser.add_argument("--log", help="New JSONL file for rf.log")
    parser.add_argument("--open-ssid", help="Exact name of an authorized open Wi-Fi network")
    parser.add_argument("--samples", type=int, default=10, help="Active Wi-Fi rounds (1 to 240)")
    parser.add_argument("--sense-ssid", help="Authorized fixed link for passive wifi.sense")
    parser.add_argument("--gateway", action="store_true",
                        help="Include the probe gateway echo in wifi.compare")
    parser.add_argument("--probe-channel", type=int, choices=range(1, 15),
                        help="Only join open matches on this channel with wifi.path or --gateway")
    args = parser.parse_args()
    if args.probe_channel is not None and not args.gateway and "wifi.path" not in args.operations:
        parser.error("--probe-channel requires wifi.path or --gateway")
    if args.gateway and "wifi.compare" not in args.operations:
        parser.error("--gateway requires wifi.compare")
    if "wifi.sense" in args.operations and not args.sense_ssid:
        parser.error("wifi.sense requires --sense-ssid")
    if {"wifi.check", "wifi.path", "wifi.compare"}.intersection(args.operations):
        if not args.open_ssid or len(args.open_ssid.encode()) > 32 or "\0" in args.open_ssid:
            parser.error("Active Wi-Fi requires --open-ssid (1 to 32 UTF-8 bytes)")
        if not 1 <= args.samples <= 240:
            parser.error("Active Wi-Fi requires 1 to 240 samples")
    if "rf.log" in args.operations and (not args.log or args.cycles < 2):
        parser.error("rf.log needs --log PATH and at least two cycles")
    if "gatt.read" in args.operations and not args.tag:
        parser.error("gatt.read requires --tag from a prior ble.ext scan")
    try:
        with Device(args.port) as board:
            capabilities = None
            for op in args.operations:
                if op == "wifi.sense":
                    from .sensing import capture
                    print(json.dumps(capture(board, args.sense_ssid.encode().hex())), flush=True)
                    continue
                if op == "wifi.compare":
                    for row in compare(board, args.open_ssid.encode().hex(), args.samples,
                                       gateway=args.gateway, channel=args.probe_channel if args.gateway else None):
                        print(json.dumps(row), flush=True)
                    continue
                if op in ("rf.compare", "rf.log"):
                    logging = op == "rf.log"
                    for row in monitor(board, args.cycles if logging else 2, args.log if logging else None):
                        print(json.dumps(row), flush=True)
                    continue
                if capabilities is not None and op != "system.info" and op not in capabilities:
                    raise RuntimeError(f"Operation unavailable on this firmware: {op}")
                params = dict(tag=args.tag, profile=args.profile) if op == "gatt.read" else {}
                if op in ("wifi.check", "wifi.path"):
                    params = dict(ssid_hex=args.open_ssid.encode().hex(), samples=args.samples)
                    if op == "wifi.path" and args.probe_channel is not None:
                        params["channel"] = args.probe_channel
                for frame in board.run(op, **params):
                    if op == "system.info":
                        capabilities = frame.get("capabilities")
                        if not isinstance(capabilities, list):
                            raise RuntimeError("Missing firmware capabilities")
                    if op == "ble.scan" and frame.get("type") == "sample":
                        frame["name"] = bytes.fromhex(frame["name_hex"]).decode("utf-8", "replace")
                    if op == "ble.raw" and frame.get("type") == "sample":
                        frame["advertising"] = decode_ad(frame["adv_hex"])
                        frame["response"] = decode_ad(frame["rsp_hex"])
                    if op == "ble.ext" and frame.get("type") == "sample" and frame["data_status"] == 0:
                        frame["fields"] = decode_ad(frame["data_hex"], extended=True)
                    if op == "gatt.read" and frame.get("type") == "sample":
                        frame["value"] = bytes.fromhex(frame["value_hex"]).decode("utf-8", "replace")
                    print(json.dumps(frame), flush=True)
    except (OSError, SerialException, RuntimeError, ValueError, TimeoutError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
