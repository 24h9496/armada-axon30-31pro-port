#!/usr/bin/env python3
"""Apply the ZTE Axon 30 Pro (SM8350) port onto an armada-main checkout.

Usage: apply.py <armada-main> <port-dir>

Idempotent: every edit is guarded by a marker so re-running changes nothing.
The edits are deliberately small and anchored on existing upstream text, so a
later upstream rebase fails loudly instead of silently mangling a file.
"""
import os
import shutil
import sys

MARK_KERNEL_SERIES = "# ============== ZTE Axon 30 Pro (SM8350) =============="
MARK_CONFIG = "# ============== SM8350 (ZTE Axon 30 Pro) =============="
MARK_DEVICE_ENV = "# ---- ZTE Axon 30 Pro (SM8350) ----"


class Applier:
    def __init__(self, root, port):
        self.root = root
        self.port = port
        self.changed = []
        self.skipped = []

    def p(self, *parts):
        return os.path.join(self.root, *parts)

    def note(self, what):
        self.changed.append(what)

    def skip(self, what):
        self.skipped.append(what)

    @staticmethod
    def read(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()

    @staticmethod
    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    # -- primitives ------------------------------------------------------
    @staticmethod
    def same_bytes(a, b):
        """Byte-for-byte compare; firmware blobs are not text."""
        if not os.path.exists(b):
            return False
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                ca = fa.read(1 << 20)
                cb = fb.read(1 << 20)
                if ca != cb:
                    return False
                if not ca:
                    return True

    def copy_tree(self, src, dst):
        for dirpath, _dirnames, filenames in os.walk(src):
            rel = os.path.relpath(dirpath, src)
            out = os.path.join(dst, rel) if rel != "." else dst
            os.makedirs(out, exist_ok=True)
            for name in filenames:
                s = os.path.join(dirpath, name)
                d = os.path.join(out, name)
                if self.same_bytes(s, d):
                    continue
                shutil.copy2(s, d)
                self.note(f"copy {os.path.relpath(d, self.root)}")

    def append_once(self, rel, marker, text):
        path = self.p(rel)
        cur = self.read(path)
        if marker in cur:
            self.skip(f"{rel} (already patched)")
            return
        if not cur.endswith("\n"):
            cur += "\n"
        self.write(path, cur + text)
        self.note(f"append {rel}")

    def replace_once(self, rel, old, new, marker):
        path = self.p(rel)
        cur = self.read(path)
        if marker in cur:
            self.skip(f"{rel} (already patched)")
            return
        n = cur.count(old)
        if n != 1:
            raise SystemExit(
                f"{rel}: anchor found {n} times, expected 1\n-- anchor --\n{old}")
        self.write(path, cur.replace(old, new))
        self.note(f"edit {rel}")


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    root = os.path.abspath(sys.argv[1])
    port = os.path.abspath(sys.argv[2])
    if not os.path.isdir(os.path.join(root, "packages/kernel")):
        raise SystemExit(f"{root} does not look like an armada-main checkout")

    a = Applier(root, port)

    # ---- 1. kernel patches --------------------------------------------
    patch_dir = a.p("packages/kernel/patches")
    for name in ("2100-drm-panel-add-zte-rm692e1.patch",
                 "2101-arm64-builtin-dtb-for-downstream-abl.patch",
                 "2102-drm-msm-dsi-slice-per-pkt.patch"):
        src = os.path.join(port, "kernel-patches", name)
        dst = os.path.join(patch_dir, name)
        if os.path.exists(dst) and a.read(dst) == a.read(src):
            a.skip(f"packages/kernel/patches/{name} (already present)")
            continue
        shutil.copy2(src, dst)
        a.note(f"copy packages/kernel/patches/{name}")

    a.append_once(
        "packages/kernel/patches/series", MARK_KERNEL_SERIES,
        f"\n{MARK_KERNEL_SERIES}\n"
        "2102-drm-msm-dsi-slice-per-pkt.patch\n"
        "2100-drm-panel-add-zte-rm692e1.patch\n"
        "2101-arm64-builtin-dtb-for-downstream-abl.patch\n")

    # ---- 2. board DTS --------------------------------------------------
    a.copy_tree(os.path.join(port, "dts"), a.p("packages/kernel/dts"))

    # ---- 3. kernel config ---------------------------------------------
    frag = a.read(os.path.join(port, "config", "sm8350.config.fragment"))
    a.append_once("packages/kernel/config/armada-kernel.config.overrides",
                  MARK_CONFIG, "\n" + frag + "\n")

    # ---- 4. build dtbs before the kernel ------------------------------
    # arch/arm64/kernel/a31-builtin-dtb.S .incbin's the compiled DTB, so the
    # DTB has to exist before arch/arm64/kernel/ is assembled.  Upstream runs
    # "Image dtbs modules"; the AXON30PRO port needs "dtbs" first.
    a.replace_once(
        "packages/kernel/scripts/build-kernel.sh",
        'echo "==> Building Image + dtbs + modules"\n'
        'make "${MAKE_ARGS[@]}" Image dtbs modules\n',
        '# "dtbs" first: arch/arm64/kernel/a31-builtin-dtb.S .incbin\'s the\n'
        '# compiled board DTB, so it has to exist before the kernel assembles.\n'
        'echo "==> Building dtbs + Image + modules"\n'
        'make "${MAKE_ARGS[@]}" dtbs Image modules\n',
        marker='"dtbs" first: arch/arm64/kernel/a31-builtin-dtb.S')

    # ---- 5. device profile + firmware ---------------------------------
    a.copy_tree(os.path.join(port, "system_files"), a.p("system_files"))

    # ---- 6. supported DTB list ----------------------------------------
    a.append_once("system_files/usr/lib/armada/supported-dtbs",
                  "sm8350-zte-axon30pro", "\nsm8350-zte-axon30pro\n")
    # ^ appending also works when the marker check passes; keep the newline tidy
    dtbs = a.p("system_files/usr/lib/armada/supported-dtbs")
    cur = a.read(dtbs)
    fixed = "\n".join(ln for ln in cur.splitlines() if ln.strip())
    if fixed + "\n" != cur:
        a.write(dtbs, fixed + "\n")
        a.note("normalise system_files/usr/lib/armada/supported-dtbs")

    # ---- 7. device-env: model -> profile, SM8350 topology -------------
    a.replace_once(
        "system_files/usr/libexec/armada/device-env",
        '    *) profile= ;;\n',
        '    "ZTE Axon 30 Pro"|"ZTE Axon 30 Pro (P875A02)") profile=zte-axon30pro ;;\n'
        '    *) profile= ;;\n',
        marker='profile=zte-axon30pro')

    a.replace_once(
        "system_files/usr/libexec/armada/device-env",
        '    SM8550)\n',
        f'    {MARK_DEVICE_ENV}\n'
        '    SM8350)\n'
        '        : "${ARMADA_LITTLE_CORES=0-3}"\n'
        '        : "${ARMADA_BIG_CORES=4-7}"\n'
        '        : "${ARMADA_PRIME_CORES=7}"\n'
        '        : "${ARMADA_IRQ_CORES=}"\n'
        '        # Adreno 660 in this board\'s OPP table tops out at 840 MHz\n'
        '        : "${ARMADA_GPU_STOCK_MAX_MHZ:=840}"\n'
        '        ;;\n'
        '    SM8550)\n',
        marker=MARK_DEVICE_ENV)

    # ---- 8. steamos-manager device index ------------------------------
    a.copy_tree(os.path.join(port, "files"), a.p("."))

    # ---- 9. boot image geometry ---------------------------------------
    # The stock ABL on this phone boots an Android boot image v3 (no load
    # addresses, no appended DTBs); Armada's default is a v0 image addressed
    # for the ROCKNIX ABL, whose base (0x10000000) is below DDR on SM8350.
    a.replace_once(
        "system_files/usr/lib/armada/bootimg-args",
        'ARMADA_BOOTIMG_ARGS="--base 0x10000000 --pagesize 2048 '
        '--kernel_offset 0x00008000 --ramdisk_offset 0x06000000 '
        '--tags_offset 0x00000100 --header_version 0 --os_version 12.0.0"\n',
        '# Header v3: the stock ABL loads the kernel wherever it likes and takes\n'
        '# the addresses from its own table, so v0 load addresses are not used.\n'
        '# v0 addresses (base 0x10000000) would also land below DDR on SM8350.\n'
        'ARMADA_BOOTIMG_ARGS="--pagesize 4096 --header_version 3 --os_version 12.0.0"\n'
        '\n'
        '# Header v3 has no DTB section and this board boots from the DT compiled\n'
        '# into the kernel, so do not append DTBs after gzip(Image): they would be\n'
        '# fed to the decompressor as if they were part of the stream.\n'
        'ARMADA_BOOTIMG_APPEND_DTBS=0\n',
        marker="ARMADA_BOOTIMG_APPEND_DTBS")

    # The two comment blocks above/below the geometry line still describe v0.
    a.replace_once(
        "system_files/usr/lib/armada/bootimg-args",
        "# ABL/header-v0 geometry, sourced by make-bootimg.sh + "
        "armada-bootimg-update so\n"
        "# they can't drift (a mismatch ships an unbootable /KERNEL).\n",
        "# ABL boot-image geometry, sourced by make-bootimg.sh + "
        "armada-bootimg-update\n"
        "# so they can't drift (a mismatch ships an unbootable /KERNEL).\n",
        marker="# ABL boot-image geometry, sourced by")

    a.replace_once(
        "system_files/usr/lib/armada/bootimg-args",
        "# header-v0 also has extra_cmdline[1024], but the ABL may not read the "
        "overflow;\n"
        "# cap at the first field until that's confirmed on-device.\n"
        "ARMADA_CMDLINE_MAX=512\n",
        "# Header v3 puts the whole cmdline in one 1536-byte field (cmdline\\[512\\]\n"
        "# + extra_cmdline[1024]), so the old 512-byte v0 cap no longer applies.\n"
        "ARMADA_CMDLINE_MAX=1535\n",
        marker="ARMADA_CMDLINE_MAX=1535")

    a.replace_once(
        "post_process/make-bootimg.sh",
        'gzip -c "${WORK}/vmlinuz" > "${WORK}/kernel.gz"\n'
        'for _name in ${SUPPORTED_DTBS}; do\n'
        '    _dtb="${BOOTDIR}/dtb/qcom/${_name}.dtb"\n'
        '    sudo test -f "${_dtb}" || { echo "ERROR: supported DTB missing: ${_dtb}"; exit 1; }\n'
        '    sudo cat "${_dtb}" >> "${WORK}/kernel.gz"\n'
        'done\n',
        'gzip -c "${WORK}/vmlinuz" > "${WORK}/kernel.gz"\n'
        'if [ "${ARMADA_BOOTIMG_APPEND_DTBS:-1}" = 1 ]; then\n'
        '    for _name in ${SUPPORTED_DTBS}; do\n'
        '        _dtb="${BOOTDIR}/dtb/qcom/${_name}.dtb"\n'
        '        sudo test -f "${_dtb}" || { echo "ERROR: supported DTB missing: ${_dtb}"; exit 1; }\n'
        '        sudo cat "${_dtb}" >> "${WORK}/kernel.gz"\n'
        '    done\n'
        'fi\n',
        marker="ARMADA_BOOTIMG_APPEND_DTBS")

    a.replace_once(
        "system_files/usr/libexec/armada/armada-bootimg-update",
        'gzip -c "${kpath}" > "${work}/kernel.gz"\n'
        'while read -r name; do\n'
        '    [ -n "${name}" ] || continue\n'
        '    dtb="${dpath}/qcom/${name}.dtb"\n'
        '    [ -f "${dtb}" ] || { echo "armada-bootimg-update: missing DTB ${dtb}" >&2; exit 1; }\n'
        '    cat "${dtb}" >> "${work}/kernel.gz"\n'
        'done < "${DTB_LIST}"\n',
        'gzip -c "${kpath}" > "${work}/kernel.gz"\n'
        'if [ "${ARMADA_BOOTIMG_APPEND_DTBS:-1}" = 1 ]; then\n'
        '    while read -r name; do\n'
        '        [ -n "${name}" ] || continue\n'
        '        dtb="${dpath}/qcom/${name}.dtb"\n'
        '        [ -f "${dtb}" ] || { echo "armada-bootimg-update: missing DTB ${dtb}" >&2; exit 1; }\n'
        '        cat "${dtb}" >> "${work}/kernel.gz"\n'
        '    done < "${DTB_LIST}"\n'
        'fi\n',
        marker="ARMADA_BOOTIMG_APPEND_DTBS")

    # ---- report -------------------------------------------------------
    print(f"applied {len(a.changed)} change(s) to {root}")
    for c in a.changed:
        print(f"  + {c}")
    if a.skipped:
        print(f"{len(a.skipped)} already in place:")
        for s in a.skipped:
            print(f"  = {s}")


if __name__ == "__main__":
    main()