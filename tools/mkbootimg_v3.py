#!/usr/bin/env python3
"""Minimal Android boot image v3 assembler (header-only, no vendor_boot)."""
import struct
import sys

PAGE = 4096


def pad(data: bytes) -> bytes:
    return data + b"\0" * ((PAGE - len(data) % PAGE) % PAGE)


def build(kernel: bytes, ramdisk: bytes, cmdline: str) -> bytes:
    cmd = cmdline.encode()
    if len(cmd) > 1536:
        raise SystemExit("cmdline too long")
    hdr = b"ANDROID!"
    hdr += struct.pack("<IIII", len(kernel), len(ramdisk), 0, 1580)
    hdr += struct.pack("<IIII", 0, 0, 0, 0)
    hdr += struct.pack("<I", 3)
    hdr += cmd.ljust(1536, b"\0")
    assert len(hdr) == 1580, len(hdr)
    return pad(hdr) + pad(kernel) + pad(ramdisk)


def main() -> None:
    if len(sys.argv) != 5:
        raise SystemExit("usage: mkbootimg_v3.py <kernel> <ramdisk> <cmdline> <out>")
    kernel = open(sys.argv[1], "rb").read()
    ramdisk = open(sys.argv[2], "rb").read()
    img = build(kernel, ramdisk, sys.argv[3])
    open(sys.argv[4], "wb").write(img)
    print(f"wrote {sys.argv[4]} ({len(img)} bytes)")


if __name__ == "__main__":
    main()