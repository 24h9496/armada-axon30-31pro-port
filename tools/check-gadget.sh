#!/bin/bash
# 查内核里 USB gadget / ACM / configfs 的支持情况（决定自检 initramfs 怎么建控制台）
set -uo pipefail
C=/opt/armada/kbuild/linux-7.2.6/.config
echo "=== 关键 CONFIG ==="
grep -E 'CONFIG_(USB_CONFIGFS|USB_F_ACM|USB_G_SERIAL|USB_GADGET|USB_DWC3|USB_CONFIGFS_ACM|USB_LIBCOMPOSITE)=' "$C" | sort

echo
echo "=== 打包进 kernel 包里的相关 .ko ==="
M=/opt/armada/stage/lib/modules/7.2.6
for n in usb_f_acm usb_f_serial libcomposite usb-configfs dwc3 dwc3-qcom udc-core; do
    f=$(find "$M" -name "$n.ko" 2>/dev/null | head -1)
    [ -n "$f" ] && echo "  $f" || echo "  $n.ko  (未编成模块)"
done

echo
echo "=== builtin 里有没有 ==="
grep -E 'usb_f_acm|libcomposite|usb/configfs|gadget' "$M/modules.builtin" 2>/dev/null | head -10

echo
echo "=== 设备上当前 USB gadget 是什么（对照，等设备回来再跑） ==="
echo "(跳过)"