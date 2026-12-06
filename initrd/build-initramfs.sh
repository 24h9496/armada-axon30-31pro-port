#!/bin/bash
# Build the A31 boot initramfs.
#
# The Armada release ships a working initramfs; A31 only replaces its /init
# (device detection, USB gadget, serial console, root switching) and optionally
# adds a /repart payload used to install firmware / scripts onto the rootfs at
# every boot.
#
# Usage:
#   ./build-initramfs.sh <base-initramfs.cpio.gz> [output.cpio.gz]
#
# <base-initramfs.cpio.gz> is the initramfs of the Armada image for this device
# (extract it from the release boot image, or reuse the one in dist/).
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
BASE="${1:?usage: build-initramfs.sh <base-initramfs.cpio.gz> [output.cpio.gz]}"
OUT="${2:-$HERE/../dist/initramfs-a31.cpio.gz}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cd "$TMP"
gzip -dc "$BASE" | cpio -idm --quiet

install -m 0755 "$HERE/init" ./init

# Optional /repart payload: vendor firmware (adsp/), the WCN6855 BDF
# (bdwlan.e01) and the helper scripts the init copies onto the rootfs.
if [ -d "$HERE/../repart" ]; then
    mkdir -p ./repart
    cp -a "$HERE/../repart/." ./repart/
fi

find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -9 > "$OUT"
sha256sum "$OUT"
echo "initramfs written to $OUT"