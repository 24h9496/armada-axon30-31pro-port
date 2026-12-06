# 部署教程（DEPLOY）

系统装好、能进桌面之后，按本文把 A31 的设备侧配置部署进去。
所有文件都在 `system_files/` 里，按目录结构覆盖到根文件系统即可。

---

## 1. 文件清单

```
system_files/
├── usr/lib/armada/devices/zte-axon30pro.conf   # 设备档案（SteamOS 风格）
├── usr/lib/firmware/qcom/sm8350/               # ADSP/CDSP/SLPI 固件（76 个）
├── usr/local/bin/
│   ├── a31-usb-net.sh        # USB 网络静态地址（开机自动）
│   ├── a31-cpu-mode          # eco/full CPU 档位
│   ├── a31-cpu-guard         # 游戏时自动 full，空闲回 eco
│   └── a31-touch-reset       # 面板断电/上电后重置触摸
└── etc/
    ├── systemd/system/
    │   ├── a31-usb-net.service
    │   ├── a31-cpu-guard.service
    │   ├── a31-cpu-governor.service
    │   └── serial-getty@ttyGS0.service
    ├── systemd/zram-generator.conf
    └── udev/rules.d/90-a31-touch-dpms.rules
```

---

## 2. 部署命令（在设备上执行）

```bash
# 1) 复制文件（保持目录结构）
sudo cp -a system_files/usr/. /usr/
sudo cp -a system_files/etc/. /etc/

# 2) 权限
sudo chmod +x /usr/local/bin/a31-usb-net.sh /usr/local/bin/a31-cpu-mode \
              /usr/local/bin/a31-cpu-guard /usr/local/bin/a31-touch-reset

# 3) 重载服务
sudo systemctl daemon-reload
sudo systemctl enable --now a31-usb-net.service
sudo systemctl enable --now a31-cpu-governor.service
sudo udevadm control --reload-rules

# 4) 可选：游戏自动切 full 档
sudo systemctl enable --now a31-cpu-guard.service
```

---

## 3. 服务说明

| 服务 | 作用 | 备注 |
|---|---|---|
| `a31-usb-net.service` | 开机把 `usb0` 配成 `192.168.137.2/24` 并设默认路由 | NetworkManager 把 `usb0` 标为 unmanaged，故用脚本直配 |
| `a31-cpu-governor.service` | 开机把所有 cpufreq policy 设为 `schedutil` | 默认 governor 是保守的 `conservative`，动画会卡 |
| `a31-cpu-guard.service` | 10 秒轮询 Steam 游戏进程：有游戏 → `full`，退出 60 秒后 → `eco` | 不需要可不开 |
| `serial-getty@ttyGS0.service` | USB 串口控制台（115200） | 由 initramfs 写入 |
| `90-a31-touch-dpms.rules` | DRM 面板状态变化时重绑触摸 | 解决"用久了触摸失灵" |
| `zram-generator.conf` | 12 GB zram swap（lzo-rle） | 内核只有 lzo/lzo-rle |

CPU 档位手动切换：

```bash
sudo a31-cpu-mode eco     # 只留 cpu0-4，压 A55 频率（凉快、安静）
sudo a31-cpu-mode full    # 8 核全开，放开上限（游戏）
sudo a31-cpu-mode status  # 查看在线核与各簇频率
```

---

## 4. 固件

### 4.1 ADSP/CDSP/SLPI

`system_files/usr/lib/firmware/qcom/sm8350/` 已包含从 Android 分区提取的固件
（`adsp.*`、`cdsp.*`、`slpi.*`、`*.jsn`，共 76 个文件）。

> 不装 ADSP 固件时：`remoteproc0` 起不来 → 电池读数、音频、部分传感器不可用。

安装后确认：

```bash
cat /sys/class/remoteproc/remoteproc0/state   # 期望 running
```

### 4.2 WiFi BDF（可选）

ath11k 需要 vendor 的 **ELF 格式** BDF（不是裸 BDF）：

```bash
sudo mkdir -p /usr/lib/firmware/ath11k/WCN6855/hw2.1
sudo cp bdwlan.e01 /usr/lib/firmware/ath11k/WCN6855/hw2.1/board.bin
```

（WiFi 认证目前仍不稳定，见 `docs/SUMMARY-2026-12-06.md`。）

### 4.3 蓝牙固件（可选）

从 Android 的 `bluetooth_a` 分区（`/dev/sde5`）提取：

```bash
sudo mkdir -p /mnt/btfw && sudo mount -o ro /dev/sde5 /mnt/btfw
# hpbtfw10.tlv + 54 段 hpnv10.bXX -> 按 (1B 类型 + 3B LE 长度 + 载荷) 拼成 hpnv10.bin
sudo cp /mnt/btfw/image/hpbtfw10.tlv /lib/firmware/qca/
sudo cp hpnv10.bin /lib/firmware/qca/
```

（QCA 握手当前仍失败，见 `docs/SUMMARY-2026-12-06.md`。）

---

## 5. 会话与 Steam

- 系统默认进 **Game Mode**（gamescope + Steam Deck UI）；
- 切桌面：`steamos-session-select plasma`；切回：`steamos-session-select gamescope`；
- Steam 用户数据目录：`~/.local/share/Steam`；
- ARM64 Proton：`/usr/share/steam/compatibilitytools.d/proton-cachyos-*-arm64`。

---

## 6. 部署后验证清单

```bash
# 网络
ping -c1 192.168.137.1 && ip -br addr show usb0     # 期望 192.168.137.2/24

# 会话
loginctl list-sessions                              # gamescope 会话
pgrep -x gamescope

# 触摸
libinput debug-events --show-keycodes 2>/dev/null | head -3

# 电池/固件
cat /sys/class/remoteproc/remoteproc0/state        # running
cat /sys/class/power_supply/battery/capacity        # 电量百分比

# zram
zramctl                                             # zram0 12G

# CPU
a31-cpu-mode status
```

全部通过 = 部署完成。