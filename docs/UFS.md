# UFS 分区和格式化

这块板子的 UFS 分好几个 LUN，Linux 下看到的是不同的块设备。改分区表风险最高，
动手前先把 `sgdisk -p` 的输出存一份下来。

## 设备名别靠记

| 设备 | 内容 |
|---|---|
| `/dev/sda` | 大容量数据区（userdata / Armada 根） |
| `/dev/sde` | boot_a/b、dtbo、abl、modem、dsp、bluetooth 这些小分区 |
| `/dev/sdb…sdd` | 其他 LUN，一般不用管 |

LUN 的枚举顺序会随内核和 DT 变，每次先确认：

```bash
lsblk -o NAME,SIZE,TYPE,LABEL
sudo sgdisk -p /dev/sde
sudo sgdisk -p /dev/sda
```

我们开发机现在是这么排的：

```
/dev/sda12  userdata   16G  ext4   Android 用户数据
/dev/sda13  armada     92G  ext4   Linux 根（initramfs 的 repart 弄出来的）
/dev/sde11  boot_a     96M
/dev/sde37  boot_b     96M
/dev/sde8   abl_a      1M   （别动）
/dev/sde34  abl_b      1M   （别动）
```

官方 Armada 的装法更简单，就两行：

```
/dev/sda12  userdata  ~108G  ext4  LABEL=ARMADA
/dev/sde37  boot_b    96M
```

## 根文件系统有两种塞法

**整盘镜像（官方 rootfs.img.gz）。** 镜像里就是完整的 ext4，不用 mkfs，直接写：

```bash
gzip -dc rootfs.img.gz > rootfs.img
fastboot flash userdata rootfs.img
```

或者不占 PC 磁盘，边解压边写：

```sh
gzip -dc /mnt/usb/rootfs.img.gz | dd of=/dev/sda12 bs=4M status=progress
```

**自己维护 rootfs 的话**，先格式化再解包：

```sh
mkfs.ext4 -L ARMADA /dev/sda12
mount /dev/sda12 /mnt
tar -xzpf rootfs.tar.zst -C /mnt
sync && umount /mnt
```

## 分区重排（repart）

开发机上我们想把 Android 的数据留着，所以从 userdata 尾部切了一块出来做 `armada`
分区。这段是 initramfs 开机时自动做的，逻辑在 `initrd/init` 里：

```sh
st13=$(sgdisk -p /dev/sda | awk '$1=="13"{print $2}')
if [ "$st13" = "17609512" ]; then
    sgdisk --delete=14 /dev/sda
    sgdisk --delete=13 /dev/sda
    sgdisk --new=13:6075176:30572538 --typecode=13:8300 \
           --change-name=13:armada /dev/sda
    blockdev --rereadpt /dev/sda
fi
```

扇区号是这台机器原始分区表算出来的，**别的机器别照抄**。要手动做就先 `--print` 看清楚，
自己算边界，然后：

```bash
sudo sgdisk --new=13:<start>:<end> --typecode=13:8300 --change-name=13:armada /dev/sda
sudo partprobe /dev/sda
```

## 检查

```bash
sudo blkid /dev/sda12        # 期望 TYPE="ext4" LABEL="ARMADA"
sudo mount -o ro /dev/sda12 /mnt && ls /mnt | head
```

## 几条红线

- `abl_a/abl_b`、`xbl_a/b` 不要碰，碰了变砖；
- 改分区表前先 `--print` 记下来；
- `fastboot flash userdata` 是整分区覆盖，数据先备份；
- 改完分区表记得 `partprobe`（或者 `blockdev --rereadpt`），不然内核还用旧表；
- 拿不准先用 `sgdisk` 拿个镜像文件练一遍命令。