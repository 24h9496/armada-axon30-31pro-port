#!/bin/bash
# 自检镜像 v2：不依赖串口。
#   1) 把诊断信息写进现有 Ubuntu 根（/a31-selftest.log），事后 SSH 取
#   2) 尽力拉起 USB gadget ACM 控制台（ttyGS0）作为旁路
#   3) 等 120 秒后 reboot -f，自动回到 Ubuntu
set -euo pipefail

IMAGE=${1:-/opt/armada/stage/lib/modules/7.2.6/vmlinuz}
MODS=${2:-/opt/armada/stage/lib/modules/7.2.6}
BUSYBOX=${3:-/opt/busybox-aarch64}
OUT=${4:-/opt/armada/out}
W=/opt/armada/selftest2

rm -rf "$W"; mkdir -p "$W/root"/{bin,proc,sys,dev,tmp,mnt,lib,mods,etc}
cp -a "$BUSYBOX" "$W/root/bin/busybox"; chmod +x "$W/root/bin/busybox"
for a in sh ls cat mount umount insmod sleep reboot poweroff echo grep head tr cut dmesg od mkdir sync ln printf test awk sed; do
    ln -sf busybox "$W/root/bin/$a"
done

# 需要的模块（gadget 控制台用）
for f in drivers/usb/gadget/libcomposite.ko \
         drivers/usb/gadget/function/u_serial.ko \
         drivers/usb/gadget/function/usb_f_acm.ko ; do
    [ -f "$MODS/kernel/$f" ] && cp -a "$MODS/kernel/$f" "$W/root/mods/" || true
done
ls -la "$W/root/mods/" || true

cat > "$W/root/init" <<'INIT'
#!/bin/busybox sh
export PATH=/bin
/bin/mount -t proc proc /proc
/bin/mount -t sysfs sys /sys
/bin/mount -t devtmpfs dev /dev 2>/dev/null
/bin/mount -t configfs none /sys/kernel/config 2>/dev/null

LOG=/tmp/selftest.log
mkdir -p /tmp
: > "$LOG"
say() { echo "$@" >> "$LOG"; }

# ---------- 尽力建 gadget ACM 控制台 ----------
GADGET_OK=no
for m in libcomposite u_serial usb_f_acm; do
    /bin/insmod /mods/$m.ko 2>>"$LOG" || say "insmod $m failed"
done
if [ -d /sys/kernel/config/usb_gadget ]; then
    G=/sys/kernel/config/usb_gadget/g1
    mkdir -p "$G" 2>/dev/null && cd "$G" || true
    if [ -d "$G" ]; then
        echo 0x1d6b > idVendor 2>/dev/null
        echo 0x0104 > idProduct 2>/dev/null
        mkdir -p strings/0x409 2>/dev/null
        echo a31 > strings/0x409/serialnumber 2>/dev/null
        echo a31 > strings/0x409/manufacturer 2>/dev/null
        echo selftest > strings/0x409/product 2>/dev/null
        mkdir -p configs/c.1/strings/0x409 2>/dev/null
        echo acm > configs/c.1/strings/0x409/configuration 2>/dev/null
        mkdir -p functions/acm.usb0 2>/dev/null
        ln -sf "$G/functions/acm.usb0" "$G/configs/c.1/" 2>/dev/null
        UDC=$(ls /sys/class/udc 2>/dev/null | head -1)
        [ -n "$UDC" ] && echo "$UDC" > UDC 2>/dev/null && GADGET_OK=yes
        say "udc=$UDC gadget=$GADGET_OK"
    fi
fi
CON=/dev/ttyGS0
[ -e "$CON" ] || CON=/dev/null
say "console=$CON"

# ---------- 采集 ----------
say "############ A31 SELFTEST ############"
say "uptime: $(cat /proc/uptime)"
say "model      : $(cat /proc/device-tree/model 2>/dev/null | tr -d '\0')"
say "compatible : $(tr '\0' ' ' < /proc/device-tree/compatible 2>/dev/null)"
say "msm-id hex : $(od -An -tx1 /proc/device-tree/qcom,msm-id 2>/dev/null | tr -s ' ' | head -2 | tr '\n' ' ')"
say ""
say "--- 块设备 ---"
for d in /dev/sd* /dev/mmcblk* /dev/nvme*; do
    [ -b "$d" ] && say "  $d $(cat /sys/class/block/$(basename $d)/size 2>/dev/null) sectors"
done
say ""
say "--- 面板 / DRM ---"
for d in /sys/bus/mipi-dsi/devices/*/; do
    [ -e "$d" ] || continue
    say "  dsi $(basename $d) driver=$(basename "$(readlink "$d/driver" 2>/dev/null)" 2>/dev/null)"
done
for s in /sys/class/drm/*/status; do
    [ -e "$s" ] && say "  $(dirname $s | xargs basename)/status = $(cat $s)"
done
say "fb: $(cat /proc/fb 2>/dev/null | tr '\n' ' ')"
say "backlight: $(ls /sys/class/backlight 2>/dev/null | tr '\n' ' ')"
say ""
say "--- GPU ---"
say "dri: $(ls /sys/class/drm 2>/dev/null | tr '\n' ' ')"
say "gpu freq=(cur $(cat /sys/class/devfreq/3d00000.gpu/cur_freq 2>/dev/null)) (max $(cat /sys/class/devfreq/3d00000.gpu/max_freq 2>/dev/null))"
say ""
say "--- 远端处理器 ---"
for r in /sys/class/remoteproc/remoteproc*/; do
    [ -e "$r" ] || continue
    say "  $(cat $r/name 2>/dev/null): state=$(cat $r/state 2>/dev/null) fw=$(cat $r/firmware 2>/dev/null)"
done
say ""
say "--- 输入 ---"
grep -E '^N: Name' /proc/bus/input/devices 2>/dev/null | sed 's/^/  /' >> "$LOG"
say ""
say "--- 完整 dmesg（截断到 4000 行）---"
dmesg 2>/dev/null | tail -4000 >> "$LOG"
say "############ END ############"

# ---------- 写入 Ubuntu 根 ----------
WROTE=no
for d in /dev/sda* /dev/mmcblk*p* ; do
    [ -b "$d" ] || continue
    if /bin/mount -t ext4 -o rw,noatime "$d" /mnt 2>/dev/null; then
        if [ -f /mnt/etc/os-release ] && [ -d /mnt/opt/k73 ]; then
            cp -f "$LOG" /mnt/a31-selftest.log 2>/dev/null && WROTE=yes
            /bin/sync
        fi
        /bin/umount /mnt 2>/dev/null
        [ "$WROTE" = yes ] && break
    fi
done
say "wrote_to_ubuntu=$WROTE"

# gadget 控制台也回放一份
if [ "$CON" != /dev/null ]; then
    cat "$LOG" > "$CON" 2>/dev/null
    echo "" > "$CON"
    echo "=== selftest done, wrote_root=$WROTE, shell on this line; 120s 后自动重启 ===" > "$CON"
fi

# ---------- 给 120 秒窗口，然后回 Ubuntu ----------
/bin/sleep 120
/bin/sync
/bin/reboot -f
INIT
chmod +x "$W/root/init"

echo "=== 打包 initramfs ==="
cd "$W/root"
find . -print0 | cpio --null -ov --format=newc 2>/dev/null | gzip -9 > "$W/initramfs.cpio.gz"
ls -la "$W/initramfs.cpio.gz"

echo "=== 组镜像（v3）==="
CMDLINE="console=ttyMSM0,115200n8 console=ttyGS0,115200 earlycon=msm_geni_serial,0x98c000 ignore_loglevel loglevel=8 log_buf_len=2M rdinit=/init msm.vram=0 vt.global_cursor_default=0 pcie_aspm=off"
gzip -9 -c "$IMAGE" > "$W/Image.gz"
python3 /opt/armada/src/armada-main/build_files/vendor/mkbootimg/mkbootimg.py \
    --pagesize 4096 --header_version 3 --os_version 12.0.0 \
    --kernel "$W/Image.gz" --ramdisk "$W/initramfs.cpio.gz" \
    --cmdline "$CMDLINE" -o "$OUT/boot-selftest.img"
ls -la "$OUT/boot-selftest.img"
sha256sum "$OUT/boot-selftest.img" | tee "$OUT/boot-selftest.img.sha256"