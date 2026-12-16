"""Preflight the pinned ESP32-C6 application before an upload."""
import hashlib
from pathlib import Path


def check_image(elf, image):
    if (len(image) < 240 or len(image) > 0x300000 or image[12:14] != b"\x0d\x00"
            or image[23] != 1 or hashlib.sha256(image[:-32]).digest() != image[-32:]):
        raise ValueError("Invalid ESP32-C6 application size, target or SHA-256")
    digest = hashlib.sha256(elf).digest()
    # ESP image header + first segment header + esp_app_desc_t digest offset.
    if image[:1] != b"\xe9" or image[24 + 8 + 144:24 + 8 + 176] != digest:
        raise ValueError("Application image does not match the ELF")
    if b"usb_serial_jtag_driver_install\0" not in elf:
        raise ValueError("Missing USB Serial/JTAG driver")
    if any(name in elf for name in (b"_ZN5HWCDC3endEv", b"_ZN5HWCDC6deinitEPv")):
        raise ValueError("Arduino HWCDC teardown can disconnect the USB port")
    return digest.hex()


if __name__ == "__main__":
    build = Path(__file__).resolve().parents[1] / "artifacts/build"
    print(check_image((build / "RadioProbe.ino.elf").read_bytes(),
                      (build / "RadioProbe.ino.bin").read_bytes()))
