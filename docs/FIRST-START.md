# 从原厂到 Linux，一步一步来

这篇把我们从原厂 Android 状态一路走到 Linux 的过程记下来。中间每一步都有坑，按顺序来，
不确定就别硬上。刷机前**先把备份做了**——我们自己的备份习惯和目录结构写在第二节。

## 1. 起始状态

一台原厂的 Axon 30 Pro：Android 13，A/B 双槽，bootloader 已解锁（我们这台是解好的；
新机要先走 ZTE 官方解锁，没解锁时 `fastboot flash` 会直接报 `Flashing is not allowed`）。

UFS 在 Linux 里分两个 LUN：`/dev/sda` 是大容量数据区（userdata），`/dev/sde` 是 boot、modem、
abl 这些系统分区。别死记设备名，动手前用 `sgdisk -p` 和 `lsblk` 确认。

## 2. 先备份

### 备份什么

- `boot_a` 和 `boot_b`：Linux 起不来时回滚 Android 的引导；
- `dtbo_a` 和 `dtbo_b`：Android 的设备树覆盖，恢复 Android 时要用；
- `abl_a/b`、`xbl_a/b`：**只备份，永远别刷**；
- userdata：刷 Linux 会整块覆盖，先把照片、聊天记录这些拷出来。

### 怎么备份

我们用的是 fastboot 恢复包，刷机前放在 `E:\A31-backups\<时间>-fastboot-restore\`：

```
boot_a.img  boot_b.img  dtbo_a.img  dtbo_b.img  flash-restore.sh
```

另一个办法是在能跑 shell 的环境里直接 dd（救援镜像里就行）：

```sh
dd if=/dev/sde11 of=/usb/boot_a.img bs=1M
dd if=/dev/sde37 of=/usb/boot_b.img bs=1M
dd if=/dev/sde15 of=/usb/dtbo_a.img bs=1M
dd if=/dev/sde41 of=/usb/dtbo_b.img bs=1M
```

最彻底的是 EDL 整盘 dump（需要 firehose loader 和分区 XML），我们没做——因为手上没有官方的
9008 线刷包，光 dump 出来也刷不回去。

Android 数据用 `adb pull /sdcard ~/android-backup` 或者云备份先弄出来。

## 3. 进 fastboot

长按电源 15 秒关机，然后按住音量下 + 电源，看到 bootloader 画面松手。PC 上 `fastboot devices`
能看到序列号就对了。

## 4. rootfs 是怎么写进去的

Armada 的 `rootfs.img.gz` 是一个**完整的 ext4 文件系统镜像**，一百多 G。写入的时候不用先
`mkfs`——镜像里已经有文件系统了，直接按字节写进分区。

官方流程最省事：

```bash
# boot 进 boot_b（Armada 用的槽）
fastboot flash boot_b boot.img

# 解出整盘镜像再刷进 userdata
gzip -dc rootfs.img.gz > rootfs.img
fastboot flash userdata rootfs.img
rm -f rootfs.img
```

`rootfs.img` 解出来一百多 G，PC 没地方就边解压边写（在设备 shell 或者救援环境里）：

```sh
gzip -dc /mnt/usb/rootfs.img.gz | dd of=/dev/sda12 bs=4M status=progress
sync
```

想完全手动来（自己维护 rootfs 的时候）：

```sh
mkfs.ext4 -L ARMADA /dev/sda12     # 清空
mount /dev/sda12 /mnt
tar -xzpf rootfs.tar.zst -C /mnt
sync && umount /mnt
```

分区的排布和重排见 `UFS.md`。

## 5. 第一次开机

`fastboot reboot` 之后：

- 屏幕亮说明显示驱动正常；
- 插上 USB，PC 会冒出个串口（115200 8N1），设备侧是 `/dev/ttyGS0`，登录 `armada`/`armada`；
- 卡住的话先看屏幕（console=tty0 也在），再插串口看内核日志。

## 6. 真进不去 bootloader 的时候（EDL）

关机，按住音量上 + 音量下，再插 USB。设备管理器里出现 `Qualcomm HS-USB QDLoader 9008`
就是进了 EDL——机器没死，只是 bootloader 进不去。用 qfil / edl 工具刷回原厂固件。
这层需要本机的 firehose 和 rawprogram XML，没有的话就得找官方线刷包。

9008 也进不去就是硬件问题，得拆机短接，不在软件能救的范围。

## 7. 我们踩过的

- `fastboot boot` 在这台机器上不工作，只能 `flash`；
- 刷完起不来：进 fastboot 刷回 `dist/armada-boot-a31-nosusp.img`；
- 开机老掉到 Android：A/B 槽的重试计数用完了，`fastboot set_active a` 重置一下；
- 不插 USB 起不来：老镜像的 initramfs 会把输出去接 `ttyGS0`，没主机就卡住。
  用 `dist/armada-boot-a31-nousbhang.img`，已经修了。