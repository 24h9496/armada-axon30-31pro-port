#!/bin/bash
# 内核构建完成后的整条流水线：解包→重打 boot 镜像→校验→QEMU→出报告
set -euo pipefail

ARM=/opt/armada/src/armada-main
TAR="$ARM/packages/kernel/out/armada-kernel-7.2.6.tar.zst"
STAGE=/opt/armada/stage
OUT=/opt/armada/out

[ -f "$TAR" ] || { echo "缺少内核包: $TAR"; exit 1; }
echo "=== 内核包 ==="
ls -lh "$TAR" "$TAR.sha256"
cat "$TAR.sha256"

echo
echo "=== 重新解包 staging ==="
rm -rf "$STAGE"
mkdir -p "$STAGE"
tar --zstd -xf "$TAR" -C "$STAGE"
ls "$STAGE/lib/modules/7.2.6/" | head -3
echo "模块数: $(find "$STAGE/lib/modules/7.2.6/kernel" -name '*.ko' | wc -l)"

echo
echo "=== 重打 boot 镜像 + 设备增量 ==="
bash /opt/armada/port/tools/build-bootimg.sh "$ARM" "$STAGE/lib/modules/7.2.6/vmlinuz" "$OUT"

echo
echo "=== 结构校验 ==="
python3 /opt/armada/port/tools/verify-output.py \
    "$OUT/boot_b.img" "$STAGE" \
    "$STAGE/lib/modules/7.2.6/dtb/qcom/sm8350-zte-axon30pro.dtb"

echo
echo "=== QEMU 冒烟 ==="
bash /opt/armada/port/tools/qemu-smoke.sh "$STAGE/lib/modules/7.2.6/vmlinuz" \
    /opt/armada/delta/initramfs-7.2.6.img || true

echo
echo "=== 生成 BUILD-RESULTS.md ==="
python3 /opt/armada/port/tools/collect-results.py > /dev/null
echo OK

echo
echo "=== 全部完成 $(date) ==="