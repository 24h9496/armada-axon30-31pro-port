# 装系统

装好之后大概是这样：开机进 Game Mode，能连 USB 网络，串口能登。下面按顺序做。

## 前提

解锁过的机器（没解锁先解锁，不然 `fastboot flash` 直接拒绝），PC 上有 platform-tools，
电量 50% 以上，全程别断电。原厂分区没备份的话先回 `FIRST-START.md` 做备份。

进 fastboot：长按电源 15 秒关机 → 按住音量下 + 电源。

## 分区长这样

| 设备 | 名字 | 大小 | 干什么的 |
|---|---|---|---|
| `/dev/sda12` | userdata | ~108G | Armada 根文件系统（ext4，LABEL=ARMADA） |
| `/dev/sda13` | armada | ~92G | 开发机后来切出来的根，第一次装不需要 |
| `/dev/sde11` | boot_a | 96M | Android 引导（别动） |
| `/dev/sde37` | boot_b | 96M | Armada 的 boot |
| `/dev/sde9` | dsp_a | 64M | ADSP 固件（ext4） |
| `/dev/sde5` | bluetooth_a | - | 蓝牙固件（vfat） |
| `/dev/sde8` / `sde34` | **abl_a/b** | 1M | **不能刷，刷了变砖** |

## 干净装 Armada

官方发布包（`P875A02-Armada/`）里是 `boot.img`、`rootfs.img.gz` 和两个一键脚本。手动做就是：

```bash
fastboot flash boot_b boot.img

gzip -dc rootfs.img.gz > rootfs.img
fastboot flash userdata rootfs.img
rm -f rootfs.img

fastboot reboot
```

这一步会清空 Android 的 userdata，Android 系统本身（另一个槽）不动。想留数据就别走这条，
看 `UFS.md` 里重排分区的部分。

## 换成我们的 boot

Armada 官方镜像里已经有显示和触摸驱动。我们这版内核在上面又修了 USB、DSP、DAPM 容错，
还修了不插 USB 起不来的问题：

```bash
fastboot flash boot_b dist/armada-boot-a31-nousbhang.img
fastboot reboot
```

`dist/` 里两个镜像：`nousbhang` 是平时用的，`nosusp` 是回滚用的稳定版（禁 suspend，
串口和唤醒问题最少）。开发机上我们 Linux 放 boot_a、Android 留 boot_b，用 `set_active a` 切；
两种槽位都行，boot 镜像和 rootfs 对得上就行。

## 起来之后

rootfs 起起来后按 `DEPLOY.md` 把 `system_files/` 放进去（服务、脚本、固件）。

第一次启动确认几件事：

- 屏幕亮（面板驱动 OK）；
- 插 USB 后 PC 出现串口，登录 `armada`/`armada`；
- `usb0` 拿到 `192.168.137.2`，PC 那边开 ICS 就能上网，`ssh armada@192.168.137.2`。

## 回滚

| 情况 | 怎么办 |
|---|---|
| 新 boot 起不来 | 进 fastboot，刷回 `dist/armada-boot-a31-nosusp.img` |
| 想回 Android | `fastboot set_active b`（Android 在哪槽就设哪槽）然后重启 |
| 老掉到 Android | A/B 槽的重试次数用完了，`fastboot set_active a` 重置 |
| 彻底黑砖 | EDL（音量上+音量下+插线，9008 模式），用官方线刷包恢复 |

```bash
fastboot flash boot_b dist/armada-boot-a31-nosusp.img
fastboot set_active b
fastboot reboot
```

## 保留 Android 数据的装法（进阶）

开发机是这么排的：先按官方流程装好，再用 initramfs 的 repart 把 userdata 尾部切出独立的
`armada` 分区，Android 的 userdata 缩到 16G，Linux 从 sda13 起。要改 GPT，比官方流程危险，
没有保留数据的需求就别折腾。