#!/bin/bash
# 核对 .mdt 头部声明的分片数与实际文件数
set -uo pipefail
D=/opt/armada/port/system_files/usr/lib/firmware/qcom/sm8350
cd "$D"
for n in adsp cdsp slpi; do
    echo "=== $n ==="
    file "$n.mdt" | cut -c1-110
    ph=$(readelf -l "$n.mdt" 2>/dev/null | awk '/LOAD/ {c++} END {print c+0}')
    frag=$(ls "$n".b[0-9][0-9] 2>/dev/null | wc -l)
    echo "  ELF LOAD 段: $ph"
    echo "  现有分片   : $frag"
    if [ "$ph" -gt 0 ]; then
        if [ "$frag" -ge "$((ph - 1))" ]; then
            echo "  ✓ 分片数量够（mdt 通常还有 1 个 hash 段）"
        else
            echo "  ✗ 分片可能不完整"
        fi
    fi
    echo "  jsn: $(ls "$n"*.jsn 2>/dev/null | tr '\n' ' ')"
    echo
done
echo "battmgr.jsn: $(ls battmgr.jsn 2>/dev/null || echo 缺失)"
echo
echo "目录总计: $(ls | wc -l) 个文件, $(du -sh . | cut -f1)"