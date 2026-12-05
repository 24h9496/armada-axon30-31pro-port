#!/bin/bash
# 不刷机的开机前置验证：在 QEMU virt 上启动本次构建的内核
#  1) 证明内核镜像本身可引导（没有编译/链接层面的损坏）
#  2) 证明「内建 DTB 接管」的门控不会误触发（virt 的 compatible 不是 qcom,lahaina）
set -uo pipefail

IMAGE=${1:-/opt/armada/stage/lib/modules/7.2.6/vmlinuz}
INITRD=${2:-/opt/armada/delta/initramfs-7.2.6.img}
LOG=/opt/armada/out/qemu-boot.log

mkdir -p /opt/armada/out
[ -f "$IMAGE" ] || { echo "缺少 $IMAGE"; exit 1; }
command -v qemu-system-aarch64 >/dev/null || { echo "缺少 qemu-system-aarch64"; exit 1; }

echo "==> QEMU 启动 (40s 上限, 无网络/无磁盘)"
timeout 40 qemu-system-aarch64 \
    -M virt -cpu cortex-a57 -m 2G -smp 2 \
    -nic none \
    -kernel "$IMAGE" \
    ${INITRD:+-initrd "$INITRD"} \
    -append "console=ttyAMA0 earlycon keep_bootcon" \
    -nographic -no-reboot \
    > "$LOG" 2>&1
rc=$?
echo "(qemu 退出码 $rc)"

echo
echo "=== 关键行 ==="
grep -aE 'Booting Linux|Machine model|Kernel command line|smp: Brought up|Kernel panic|Run /|Freeing unused' "$LOG" | head -12

echo
echo "=== 判定 ==="
model=$(grep -a -m1 'Machine model' "$LOG" | sed 's/.*Machine model: //')
echo "Machine model = ${model:-（空）}"
ok=0
if echo "$model" | grep -q 'dummy-virt\|linux,'; then
    echo "  ✓ 门控正确：bootloader 的树不是 qcom,lahaina，内核没有接管"
    ok=$((ok+1))
else
    echo "  ✗ 期望 virt 的树被保留"
fi
if grep -aq 'Booting Linux' "$LOG"; then
    echo "  ✓ 内核镜像可引导"
    ok=$((ok+1))
else
    echo "  ✗ 内核没有启动起来"
fi
if grep -aqi 'Kernel panic' "$LOG"; then
    echo "  · 有 panic（virt 上找不到 rootfs，预期）"
fi
echo "通过 $ok/2 项"
ls -la "$LOG"