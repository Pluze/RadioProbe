"""Offline lower bound on SRAM conflicts. Never authorizes a flash operation."""
import argparse
from pathlib import Path
import re


def footprint(text, symbols=""):
    def address(symbol):
        found = re.findall(r"^\s*(0x[0-9a-fA-F]+)\s+" + re.escape(symbol) +
                           r"(?:\s*=.*)?[ \t]*$", text, re.MULTILINE)
        if len(found) != 1:
            raise ValueError("Missing or ambiguous symbol " + symbol)
        return int(found[0], 16)

    start = 0x40800000
    starts = re.findall(r"^([0-9a-fA-F]+) A rp_output_start$", symbols, re.MULTILINE)
    if len(starts)!=1 or int(starts[0],16) not in (0x4080C000,0x40814000):
        raise ValueError("Missing or unknown output boundary in ELF symbols")
    limit = int(starts[0],16)
    code, heap = address("_iram_end"), address("_heap_start")
    kernel, receiver = address("accept_window"), address("rp_receiver")
    if not start <= kernel < code <= heap < 0x40880000 or not receiver:
        raise ValueError("Unexpected C6 image or kernel outside IRAM")
    for name, expected in (("_iram_end",code),("_heap_start",heap),("accept_window",kernel),("rp_receiver",receiver)):
        if not re.search(rf"^{expected:08x} [A-Za-z] {name}$", symbols, re.MULTILINE):
            raise ValueError("ELF and map disagree on "+name)
    return dict(iram_bytes=code-start, static_margin=limit-heap,
                static_overlap=max(0, heap-limit))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map", type=Path)
    parser.add_argument("symbols", type=Path, help="nm output for the matching ELF")
    args = parser.parse_args()
    report = footprint(args.map.read_text(), args.symbols.read_text())
    print(report)
    if re.search(r"^[0-9a-f]+ T shot$",args.symbols.read_text(),re.M):
        # Only the non-returning path may abandon the trial's globals.
        symbols=args.symbols.read_text()
        stack=re.findall(r"^([0-9a-f]+) b _ZL10shot_stack$",symbols,re.M)
        shot=int(re.search(r"^([0-9a-f]+) T shot$",symbols,re.M)[1],16)
        if (len(stack)!=1 or not 0x50000000<=int(stack[0],16)<=0x50003000
            or int(stack[0],16)%16 or "4080c000 A rp_output_start" not in symbols
            or not 0x40800000<=shot<0x40800000+report["iram_bytes"]<=0x4080c000):
            raise SystemExit("Invalid isolated code or stack")
        print("One-way trial only. Inspect calls, DMA isolation and stack usage separately.")
    elif report["static_overlap"]:
        raise SystemExit("Blocked by static SRAM overlap")
    print("Static check only. Task stacks, heap reservations and timing need separate proof.")
