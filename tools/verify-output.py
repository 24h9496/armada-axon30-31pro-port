#!/usr/bin/env python3
"""Verify the produced boot image and kernel package without a device.

Usage: verify-output.py <boot_b.img> <kernel-tar.zst-staging-dir> <built-dtb>
"""
import hashlib
import os
import struct
import subprocess
import sys
import zlib

ok = True


def check(cond, label, detail=""):
    global ok
    mark = "OK  " if cond else "FAIL"
    print(f"  [{mark}] {label}" + (f"  — {detail}" if detail else ""))
    if not cond:
        ok = False
    return cond


def align(n, p):
    return (n + p - 1) // p * p


def parse_bootimg(path):
    data = open(path, "rb").read()
    magic = data[0:8]
    if magic != b"ANDROID!":
        raise SystemExit(f"{path}: not an Android boot image")
    ks, rs, osv, hsz = struct.unpack("<IIII", data[8:24])
    hv, = struct.unpack("<I", data[40:44])
    cmd = data[44:44 + 1536].split(b"\x00")[0]
    return {
        "size": len(data),
        "kernel_size": ks,
        "ramdisk_size": rs,
        "header_size": hsz,
        "header_version": hv,
        "cmdline": cmd,
        "data": data,
    }


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    boot, staging, dtb = sys.argv[1:4]

    print("=" * 72)
    print("boot image:", boot)
    print("=" * 72)
    b = parse_bootimg(boot)
    check(b["header_version"] == 3, "header_version == 3", str(b["header_version"]))
    check(b["size"] == 96 * 1024 * 1024, "尺寸补齐到 96 MB",
          f"{b['size']/1048576:.0f} MB")
    check(b["header_size"] > 0, "header_size 合理", str(b["header_size"]))
    check(b"ostree=" in b["cmdline"], "cmdline 含 ostree=")
    check(b"console=ttyS0" not in b["cmdline"], "cmdline 已去掉 console=ttyS0")
    print(f"       kernel {b['kernel_size']/1048576:.1f} MB, "
          f"ramdisk {b['ramdisk_size']/1048576:.1f} MB")
    print(f"       cmdline ({len(b['cmdline'])} B): {b['cmdline'].decode('latin1')}")

    # kernel section must be a clean gzip stream with nothing appended
    off_k = align(b["header_size"], 4096)
    ksec = b["data"][off_k:off_k + b["kernel_size"]]
    check(ksec[:2] == b"\x1f\x8b", "kernel 段是 gzip")
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    image = d.decompress(ksec)
    trailing = len(ksec) - (len(ksec) - len(d.unused_data))
    check(trailing == 0, "gzip 流后没有追加数据（v3 无 DTB 段）", f"{trailing} B")
    print(f"       Image 解压后 {len(image)/1048576:.1f} MiB")

    # built-in DTBs
    hits = []
    i = image.find(b"\xd0\x0d\xfe\xed")
    while i != -1:
        hits.append(i)
        i = image.find(b"\xd0\x0d\xfe\xed", i + 1)
    check(len(hits) >= 1, "内核 Image 内含内建 DTB", f"{len(hits)} 个 FDT")

    ours = open(dtb, "rb").read()
    found = False
    for h in hits:
        ftsize = struct.unpack(">I", image[h + 4:h + 8])[0]
        blob = image[h:h + ftsize]
        if blob == ours:
            found = True
            print(f"       内建 DTB @ {h}, totalsize={ftsize}（与编译产物逐字节相同）")
            break
    check(found, "内建 DTB 与 sm8350-zte-axon30pro.dtb 一致")

    # ramdisk identity
    off_r = off_k + align(b["kernel_size"], 4096)
    ram = b["data"][off_r:off_r + b["ramdisk_size"]]
    print(f"       ramdisk sha256 {hashlib.sha256(ram).hexdigest()[:16]}…")

    print()
    print("=" * 72)
    print("kernel package staging:", staging)
    print("=" * 72)
    kroot = os.path.join(staging, "lib/modules/7.2.6")
    check(os.path.isdir(kroot), "lib/modules/7.2.6 存在")

    vmlinuz = os.path.join(kroot, "vmlinuz")
    check(os.path.exists(vmlinuz), "vmlinuz 存在")
    if os.path.exists(vmlinuz):
        same = open(vmlinuz, "rb").read() == image
        check(same, "vmlinuz 与 boot 镜像里的 Image 一致")

    builtin = os.path.join(kroot, "modules.builtin")
    if os.path.exists(builtin):
        txt = open(builtin, encoding="utf-8", errors="replace").read()
        check("panel-zte-rm692e1" in txt, "面板驱动编进内核（modules.builtin）")
        check("drm/msm/msm.ko" in txt, "DRM/MSM 编进内核（modules.builtin）")
    # a31-builtin-dtb is a plain object, so it never appears in modules.builtin;
    # it is verified through the embedded-DTB match above.

    dtbs = os.path.join(kroot, "dtb/qcom")
    names = sorted(os.listdir(dtbs)) if os.path.isdir(dtbs) else []
    check("sm8350-zte-axon30pro.dtb" in names, "板级 DTB 已随包安装",
          f"{len(names)} 个 DTB")

    mods = 0
    for _dirpath, _dirs, files in os.walk(os.path.join(kroot, "kernel")):
        mods += sum(1 for f in files if f.endswith(".ko"))
    check(mods > 1000, "模块数量合理", f"{mods} 个 .ko")

    print()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())