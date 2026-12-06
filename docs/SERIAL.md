# 串口：没有串口线，就自己造一个

这台机器没有引出来的 UART 焊盘。我们用 USB gadget 的方案：设备把自己枚举成一个 USB 串口
（顺便带一张网卡），PC 上看到 `COM<n>`，设备侧对应 `/dev/ttyGS0`。一根 USB 线同时解决
调试和上网。

## 它怎么来的

dwc3 控制器工作在 peripheral 模式，initramfs 里用 configfs 建了一个 gadget：

```
dwc3 (a600000.usb, peripheral)
 └─ UDC usb@a600000
     └─ gadget "g1"
         ├─ acm.usb0 → /dev/ttyGS0   （控制台）
         └─ ncm.usb0 → usb0          （网卡）
```

内核要有这些配置（内核片段里已经有）：

```
CONFIG_USB_GADGET=y
CONFIG_USB_CONFIGFS=y
CONFIG_USB_CONFIGFS_ACM=y
CONFIG_USB_CONFIGFS_NCM=y
CONFIG_USB_DWC3=y
CONFIG_USB_DWC3_QCOM=y
```

设备树里 `usb_1_dwc3` 保持 `dr_mode = "peripheral"`（或者 otg + role-switch）。USB2 HS 就够，
别去开 QMP USB3——那玩意一开 dwc3 就起不来，整机没有 USB。

## initramfs 里做了什么

`initrd/init` 在 `switch_root` 之前建 gadget，核心就这几行：

```sh
mount -t configfs none /sys/kernel/config
G=/sys/kernel/config/usb_gadget/g1
mkdir -p $G
echo 0x1d6b > $G/idVendor
echo 0x0104 > $G/idProduct
mkdir -p $G/functions/acm.usb0
ln -sf $G/functions/acm.usb0 $G/configs/c.1/
UDC=$(ls /sys/class/udc | head -1)
[ -n "$UDC" ] && echo "$UDC" > $G/UDC
```

然后关键的一点——**只有主机真的插着，才把 init 的输出接到串口**：

```sh
UDC_STATE=$(cat /sys/class/udc/*/state)
if [ -c /dev/ttyGS0 ] && [ "$UDC_STATE" = "configured" ]; then
    exec 3<>/dev/ttyGS0 && exec <&3 >&3 2>&1
fi
```

之前不是这样的：不管有没有主机都往 `ttyGS0` 上写，结果没插线的时候 ACM 的写路径堵住，
init 卡在 `switch_root` 前面，机器就"必须插着 USB 才能开机"。改成上面这样，没主机就老老实实
留在 `/dev/console`（屏幕），启动照常。

系统起来后由 systemd 接管，`serial-getty@ttyGS0.service` 起一个 agetty。

## PC 这边

Windows 上就是"USB 串行设备 (COM<n>)"，115200 8N1，不要流控。Linux 上是 `/dev/ttyACM<n>`。

找端口的办法（别写死 COM26，每次重启号可能变）：

```powershell
[System.IO.Ports.SerialPort]::GetPortNames()
```

```bash
ls /dev/ttyACM*
```

连上之后登录 `armada`/`armada`（sudo 同密码），可以 `journalctl -b`、`dmesg`、ssh 都行。

长命令别在串口里手打，转义容易出事。我们习惯本地拼好 base64 传过去：

```bash
B64=$(printf '%s' '脚本内容' | base64 -w0)
# 串口里执行：echo $B64 | base64 -d | bash
```

## 卡住了怎么办

**suspend 之后串口必挂。** dwc3 gadget 的端点在 resume 之后不恢复，换过几个内核都一样。
所以日常用禁 suspend 的镜像（`armada-boot-a31-nosusp`），不要用 rtcwake 唤醒。

**切到 host 模式之后 gadget 会消失。** `/sys/class/udc` 里的设备被移除，内核不会自动切回来，
得手动重绑（把 role 写回 device，再把 UDC 写回 gadget）。这也是为什么我们平时不去切 host。

**不插 USB 起不来**：用 `dist/armada-boot-a31-nousbhang.img`，就是上面那个修复。

设备侧看状态：

```bash
cat /sys/class/udc/*/state        # not attached / configured
ls -l /dev/ttyGS0
ls /sys/kernel/config/usb_gadget/g1/
```

PC 侧确认设备在不在：

```powershell
Get-CimInstance Win32_PnPEntity | Where-Object { $_.DeviceID -match 'VID_1D6B' }
```