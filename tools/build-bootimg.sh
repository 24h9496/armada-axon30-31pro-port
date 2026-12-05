#!/bin/bash
# 用本次构建的内核 + 发布镜像的 initramfs/BLS，产出可 fastboot 刷入 boot_b 的镜像
# 不修改发布镜像，也不接触设备
#
# 用法: build-bootimg.sh <armada-main> <Image> <out-dir>
set -euo pipefail

ARM=${1:-/opt/armada/src/armada-main}
IMAGE=${2:-/opt/armada/kbuild/linux-7.2.6/arch/arm64/boot/Image}
OUT=${3:-/opt/armada/out}

IMG=/opt/armada/disk.raw
MNT=/opt/armada/mnt
WORK=/opt/armada/delta

mkdir -p "$MNT"/ext "$WORK" "$OUT"
[ -f "$IMAGE" ] || { echo "缺少内核 Image: $IMAGE"; exit 1; }

echo "==> 挂载发布镜像 p2（只读）取 initramfs 与 BLS"
LOOP=$(losetup -Pf --show "$IMG")
cleanup() { umount "$MNT/ext" 2>/dev/null || true; losetup -d "$LOOP" 2>/dev/null || true; }
trap cleanup EXIT
mount -t ext4 -o ro "${LOOP}p2" "$MNT/ext"

BOOTDIR=$(find "$MNT/ext/ostree" -maxdepth 1 -type d -name 'default-*' | head -1)
echo "BOOTDIR=$BOOTDIR"
cp -a "$BOOTDIR/initramfs-7.2.6.img" "$WORK/initramfs-7.2.6.img"
BLS=$(ls "$MNT/ext"/loader*/entries/*.conf | head -1)
cp -a "$BLS" "$WORK/ostree-1.conf"
rm -rf "$WORK/dtb-release"
cp -a "$BOOTDIR/dtb" "$WORK/dtb-release"
cleanup
trap - EXIT

echo
echo "==> 用 armada 的转换逻辑从 BLS 生成 cmdline"
. "$ARM/system_files/usr/lib/armada/bootimg-args"
OPTIONS=$(sed -n 's/^options //p' "$WORK/ostree-1.conf" | head -1)
CMDLINE=$(armada_bootimg_cmdline "$OPTIONS")
echo "cmdline (${#CMDLINE} B): $CMDLINE"
[ "${#CMDLINE}" -le "${ARMADA_CMDLINE_MAX}" ] || { echo "cmdline 超长"; exit 1; }

echo
echo "==> 组包（v3 头，不追加 DTB）"
gzip -9 -c "$IMAGE" > "$WORK/Image.gz"
ls -la "$IMAGE" "$WORK/Image.gz" "$WORK/initramfs-7.2.6.img"

MKBOOTIMG="$ARM/build_files/vendor/mkbootimg/mkbootimg.py"
python3 "$MKBOOTIMG" \
    --kernel "$WORK/Image.gz" \
    --ramdisk "$WORK/initramfs-7.2.6.img" \
    ${ARMADA_BOOTIMG_ARGS} \
    --os_patch_level "$(date '+%Y-%m')" \
    --cmdline "$CMDLINE" \
    -o "$OUT/boot_b.img"

echo
echo "==> 补齐到 boot_b 分区大小（96 MB，整分区覆盖）"
truncate -s $((96 * 1024 * 1024)) "$OUT/boot_b.img"
ls -la "$OUT/boot_b.img"
sha256sum "$OUT/boot_b.img" | tee "$OUT/boot_b.img.sha256"

echo
echo "==> 生成设备增量包（rootfs 侧要覆盖的文件）"
DELTA="$OUT/armada-a31-device-delta"
rm -rf "$DELTA"
mkdir -p "$DELTA"
cd "$ARM"
for f in \
    system_files/usr/lib/armada/devices/zte-axon30pro.conf \
    system_files/usr/lib/armada/supported-dtbs \
    system_files/usr/lib/armada/bootimg-args \
    system_files/usr/libexec/armada/device-env \
    system_files/usr/libexec/armada/armada-bootimg-update ; do
    mkdir -p "$DELTA/$(dirname "$f")"
    cp -a "$f" "$DELTA/$f"
done
mkdir -p "$DELTA/packages/steamos-manager/devices"
cp -a packages/steamos-manager/devices/sm8350.toml "$DELTA/packages/steamos-manager/devices/"
mkdir -p "$DELTA/system_files/usr/lib/firmware/qcom"
cp -a system_files/usr/lib/firmware/qcom/sm8350 "$DELTA/system_files/usr/lib/firmware/qcom/"

# 内核产物：整目录 + 板级 DTB
mkdir -p "$DELTA/kernel"
cp -a /opt/armada/src/armada-main/packages/kernel/out/armada-kernel-7.2.6.tar.zst* "$DELTA/kernel/" 2>/dev/null || true
cp -a /opt/armada/kbuild/linux-7.2.6/arch/arm64/boot/dts/qcom/sm8350-zte-axon30pro.dtb "$DELTA/kernel/"

# 手机上 /KERNEL 由 PC 端 fastboot 写入，没有 ESP；屏蔽设备端重生成服务
mkdir -p "$DELTA/rootfs-etc/systemd/system"
ln -sfn /dev/null "$DELTA/rootfs-etc/systemd/system/armada-bootimg-sync.service"

cat > "$DELTA/APPLY-TO-RELEASE.md" <<'EOF'
# 把本增量应用到 armada 发布镜像

前提：已挂载发布镜像三个分区（p1 FAT = 启动、p2 ext4 = /boot、p3 btrfs = root）。

```sh
R=<p3>/root/ostree/deploy/default/deploy/<hash>.0
B=<p2>/ostree/default-<hash>

# 1. 内核：整目录替换，保证模块与内核配套
rm -rf "$R/usr/lib/modules/7.2.6"
tar --zstd -xf kernel/armada-kernel-7.2.6.tar.zst -C "$R/usr/"

# 2. 设备树（v3 boot 镜像不追加 DTB，这里只是让包内自洽）
cp -a kernel/sm8350-zte-axon30pro.dtb "$B/dtb/qcom/"
cp -a kernel/sm8350-zte-axon30pro.dtb "$R/usr/lib/modules/7.2.6/dtb/qcom/"

# 3. p2 的 vmlinuz 必须与模块目录同源
cp -a "$R/usr/lib/modules/7.2.6/vmlinuz" "$B/vmlinuz-7.2.6"

# 4. 设备档案 / 脚本
cp -a system_files/usr/. "$R/usr/"
cp -a packages/steamos-manager/devices/sm8350.toml "$R/usr/share/steamos-manager/devices/"
cp -a rootfs-etc/systemd/system/armada-bootimg-sync.service "$R/etc/systemd/system/"

# 5. 重新生成 p1 的 /KERNEL（v3 头，见 tools/build-bootimg.sh）
```

> 手机不走这条路：本机启动分区是 `boot_b`，
> 用 `fastboot flash boot_b boot_b.img`；rootfs 另装进 `userdata`。
EOF

du -sh "$DELTA"
tar -C "$OUT" -cJf "$OUT/armada-a31-device-delta.tar.xz" armada-a31-device-delta
ls -lh "$OUT"
echo
echo "=== 完成 $(date) ==="