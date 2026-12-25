"""Update only app0 on a backed-up RadioProbe already in ROM download mode."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time

from check_image import check_image

ROOT = Path(__file__).resolve().parents[1]


def upload(port, tool, capture_table=None):
    build = ROOT / "artifacts/build"
    image = (build / "RadioProbe.ino.bin").read_bytes()
    expected = check_image((build / "RadioProbe.ino.elf").read_bytes(), image)
    partitions = (build / "RadioProbe.ino.partitions.bin").read_bytes()
    if partitions[64:76] != bytes.fromhex("aa50 0010 00000100 00003000"):
        raise ValueError("Expected 3 MiB app0 at 0x10000")
    if capture_table is not None:
        partitions = Path(capture_table).read_bytes()
        if hashlib.sha256(partitions).hexdigest() != (
                "014525d34e290dc5939705c9ae5a2bf012eaf3a8ff120ac6b1e5e17251109caf"):
            raise ValueError("Unrecognized capture partition table")
        if len(image) > 0x200000:
            raise ValueError("Image exceeds 2 MiB primary slot")
    backups = ROOT / "local/backups"
    digest, filename = (backups / "original.sha256").read_text().split()
    if not re.fullmatch(r"original-[0-9a-f]{12}\.bin", filename):
        raise ValueError("Expected a MAC-specific backup")
    backup = (backups / filename).read_bytes()
    if len(backup) != 4194304 or hashlib.sha256(backup).hexdigest() != digest:
        raise ValueError("Invalid original flash backup")

    command = [tool, "--chip", "esp32c6", "--port", port, "--before", "no-reset",
               "--no-stub", "--after"]
    with TemporaryDirectory() as tmp:
        table = Path(tmp) / "partitions.bin"
        table.write_bytes(partitions)
        result = subprocess.check_output(command + ["no-reset", "verify-flash", "0x8000",
                                                    str(table)], text=True, stderr=subprocess.STDOUT)
        match = re.search(r"BASE MAC:\s+([0-9a-fA-F:]+)", result)
        if not match or match[1].lower().replace(":", "") != filename[9:-4]:
            raise ValueError("Board identity differs from backup")
        app = Path(tmp) / "RadioProbe.bin"
        app.write_bytes(image)
        print("Verified backup, device, partition table and ELF", expected, flush=True)
        subprocess.run(command + ["hard-reset", "write-flash", "0x10000", str(app)], check=True)
    print("Write complete. If entered with BOOT, release BOOT and tap RESET now.", flush=True)
    return expected


def verify_restart(port, expected):
    from radioprobe import Device
    from serial import SerialException

    boots = []
    for _ in range(15):
        time.sleep(1)
        try:
            with Device(port) as board:
                request = board.send("system.info")
                info = board.receive(timeout=1)
        except (SerialException, TimeoutError):
            if boots:
                raise RuntimeError("USB reconnect failed after first response")
            continue
        if (info.get("id") != request or info.get("type") != "result"
                or info.get("protocol") != 1 or info.get("elf_sha256") != expected):
            raise RuntimeError("Unexpected running firmware")
        boots.append(info["boot"])
        if boots[-1] != boots[0]:
            raise RuntimeError("Board rebooted during USB reconnect")
        if len(boots) == 3:
            print("Verified running firmware across three sessions", expected, "boot", boots[0])
            return
    raise RuntimeError("No system.info after restart. Release BOOT, tap RESET and retry with --verify-only.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--esptool", default="esptool")
    parser.add_argument("--verify-only", action="store_true", help="No flash writes or resets")
    parser.add_argument("--capture-table", help="Verify an already migrated board against the generated capture table. Never writes the table.")
    args = parser.parse_args()
    import radioprobe  # Require the host client before writing flash.
    if args.verify_only:
        build = ROOT / "artifacts/build"
        expected = check_image((build / "RadioProbe.ino.elf").read_bytes(),
                               (build / "RadioProbe.ino.bin").read_bytes())
    else:
        expected = upload(args.port, args.esptool, args.capture_table)
    verify_restart(args.port, expected)
