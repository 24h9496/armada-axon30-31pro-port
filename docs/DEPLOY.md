# 刷完之后要放进去的东西

系统能进桌面之后，把 `system_files/` 里的东西铺进根文件系统。都是我们调试时攒下来的，
有些是修问题的，有些是让机器好用的。

## 往里放

```bash
sudo cp -a system_files/usr/. /usr/
sudo cp -a system_files/etc/. /etc/

sudo chmod +x /usr/local/bin/a31-usb-net.sh /usr/local/bin/a31-cpu-mode \
              /usr/local/bin/a31-cpu-guard /usr/local/bin/a31-touch-reset

sudo systemctl daemon-reload
sudo systemctl enable --now a31-usb-net.service a31-cpu-governor.service
sudo udevadm control --reload-rules
```

游戏自动切档那个（`a31-cpu-guard`）看你要不要，要就再 `enable --now` 它。

## 都是干什么的

**a31-usb-net** — NetworkManager 把 `usb0` 标成 unmanaged，所以开机得手动配地址。
这个脚本等 `usb0` 出来，设成 `192.168.137.2/24`，默认路由指向 PC。

**a31-cpu-governor** — 默认 governor 是 conservative，动画会卡；这个开机把所有 policy 设成
schedutil。

**a31-cpu-guard** — 每 10 秒看有没有 Steam 游戏在跑：有就切 full（8 核放开），退出 60 秒后
切回 eco（只留 cpu0-4，压 A55 频率，凉快）。

**a31-cpu-mode** — 手动切档：

```bash
sudo a31-cpu-mode eco      # 凉快安静
sudo a31-cpu-mode full     # 游戏
sudo a31-cpu-mode status   # 看在线核和频率
```

**a31-touch-reset** — GT9897 在面板断电/上电（会话重启、息屏）之后就不报点了。重绑一下
i2c 驱动就好，udev 规则会在 DRM 状态变化时自动调它。

**serial-getty@ttyGS0** — USB 串口的登录服务，115200。

**zram** — 12G zram swap，压缩用 lzo-rle（内核只编了 lzo 系）。

## 固件

ADSP/CDSP/SLPI 在 `system_files/usr/lib/firmware/qcom/sm8350/` 里（从 Android 分区抠出来的，
76 个文件）。不装的话 `remoteproc0` 起不来，电池读数、音频、部分传感器都没有。

装完确认一下：

```bash
cat /sys/class/remoteproc/remoteproc0/state    # 要 running
cat /sys/class/power_supply/battery/capacity
```

**WiFi BDF**：ath11k 要的是 vendor 的 ELF 格式 BDF，不是裸 BDF：

```bash
sudo mkdir -p /usr/lib/firmware/ath11k/WCN6855/hw2.1
sudo cp bdwlan.e01 /usr/lib/firmware/ath11k/WCN6855/hw2.1/board.bin
```

（WiFi 认证还是不稳，进度见 SUMMARY。）

**蓝牙固件**：在 `bluetooth_a` 分区（`/dev/sde5`）里，`hpbtfw10.tlv` 加 54 段 `hpnv10.bXX`。
每段是 1 字节类型 + 3 字节小端长度 + 载荷，按顺序把载荷拼起来就是 `hpnv10.bin`：

```bash
sudo mount -o ro /dev/sde5 /mnt/btfw
sudo cp /mnt/btfw/image/hpbtfw10.tlv /lib/firmware/qca/
sudo cp hpnv10.bin /lib/firmware/qca/
```

蓝牙在 DTS 里还有三个细节：`enable-gpios = <&tlmm 65>`（原来 bt_en 是 always-on，
芯片不断电，UART 波特率会停在上次的值，每次握手都超时）、`max-speed = 3000000`
（115200 发不完 TLV 段，1.5M 时钟又对不上）、`local-bd-address`（控制器报全零地址，
内核会标成 HCI_UNCONFIGURED，bluetoothd 直接看不到）。这些我们已经写进 DTS 了，
但 QCA 握手目前还是超时，见 SUMMARY。

## 会话

默认进 Game Mode（gamescope + Steam Deck UI）。切桌面：

```bash
steamos-session-select plasma
```

切回来：

```bash
steamos-session-select gamescope
```

Steam 数据在 `~/.local/share/Steam`，ARM64 Proton 在
`/usr/share/steam/compatibilitytools.d/proton-cachyos-*-arm64`。

## 检查一遍

```bash
ping -c1 192.168.137.1 && ip -br addr show usb0     # 网络
loginctl list-sessions                              # 会话
libinput debug-events 2>/dev/null | head -3         # 触摸
cat /sys/class/remoteproc/remoteproc0/state         # 固件
zramctl                                             # zram
a31-cpu-mode status                                 # CPU
```

都过了就算部署完。