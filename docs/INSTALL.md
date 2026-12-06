# 安装教程（INSTALL）

把 Armada（Arm64 SteamOS 风格系统）+ A31 移植装到 **ZTE Axon 30 Pro（P875A02）**。
本文以 **Armada 官方发布镜像的干净安装流程** 为基线，再叠加本移植包。

---

## 0. 前提与铁律

**前提**

- 已解锁 bootloader（本机已解锁；未解锁的机器需先走 ZTE 官方解锁流程）；
- PC 安装 `platform-tools`（fastboot）与 USB 驱动；
- 电量 ≥ 50%，全程不要断电；
- 已备份原厂分区（至少 `boot_a/boot_b`、`abl` 不要动就不需要）。

**铁律（违反会变砖）**

1. **绝不刷 `abl_a` / `abl_b`**（主机 `/dev/sde8`、`/dev/sde34`）；
2. **绝不刷 `xbl_a/b`**；
3. 刷机前确认 `E:\A31-backups\`（或你自己的备份目录）里有可回滚的 boot 镜像；
4. `fastboot boot` 在本机 ABL 上**无效**，只能 `fastboot flash`。

**进入 fastboot**：长按电源 15 秒关机 → 按住 **音量下 + 电源** 进入。

---

## 1. 分区地图（本机实测）

| 设备 | 分区名 | 大小 | 用途 |
|---|---|---|---|
| `/dev/sda12` | userdata | ~108 GB | **Armada 根文件系统**（ext4，标签 ARMADA） |
| `/dev/sda13` | armada | ~92 GB | 开发机后续重排出来的根（initramfs 的 repart 创建；首次安装不需要） |
| `/dev/sde11` | boot_a | 96 MB | Android 引导（原厂） |
| `/dev/sde37` | boot_b | 96 MB | **Armada boot 镜像**（官方流程刷这里） |
| `/dev/sde4` / `sde30` | modem_a/b | 220 MB | 调制解调器固件（FAT16） |
| `/dev/sde9` / `sde35` | dsp_a/b | 64 MB | ADSP/CDSP 固件（ext4，卷标 dsp） |
| `/dev/sde8` / `sde34` | **abl_a/b** | 1 MB | **绝对不能刷** |
| `/dev/sde5` | bluetooth_a | — | 蓝牙固件（vfat，`btfw/hpnv`） |

---

## 2. 干净安装 Armada（官方流程）

发布的 Armada 包（`P875A02-Armada/`）包含：

| 文件 | 说明 |
|---|---|
| `boot.img` | 引导镜像（Android bootimg v3） |
| `rootfs.img.gz` | 根文件系统（gzip 压缩的 ext4，约 108 GB） |
| `flash-all.sh` / `.bat` | 一键刷机 |
| `SHA256SUMS.txt` | 校验 |

**手动执行**（等价于 flash-all.sh）：

```bash
# 1. 刷内核（必须是 boot_b）
fastboot flash boot_b boot.img

# 2. 解压并写入根文件系统（会清空 userdata 上的全部数据）
gzip -dc rootfs.img.gz > rootfs.img
fastboot flash userdata rootfs.img
rm -f rootfs.img

# 3. 重启
fastboot reboot
```

> ⚠️ 这一步会 **清空 Android 的 userdata**；Android 系统本身（slot a）保持不动。
> 想保留 Android 数据就不要用这条流程（见文末"双系统布局"）。

---

## 3. 叠加本移植包

Armada 官方镜像已经包含显示器/触摸驱动，本移植包在这些基础上提供：

- **最新内核**（7.3.0，面板/GPU/USB/音频/DSP 修正）；
- 设备档案、部署脚本与服务（见 `DEPLOY.md`）。

### 3.1 刷入最新 boot 镜像

```bash
# 与官方流程一致：刷 boot_b（Armada 槽）
fastboot flash boot_b dist/armada-boot-a31-nousbhang.img
fastboot reboot
```

`dist/` 里的两个镜像：

| 镜像 | 用途 |
|---|---|
| `armada-boot-a31-nousbhang.img` | **推荐**：最新内核 + 无 USB 也能正常启动（initramfs 串口重定向修复） |
| `armada-boot-a31-nosusp.img` | 稳定回滚镜像（无 suspend，休眠/唤醒问题最少） |

（本机开发机把 Linux 放在 **boot_a** 并用 `fastboot set_active a`；
两种槽位都可以，只要 boot 镜像和根文件系统都在同一套方案里。）

### 3.2 部署设备文件

rootfs 起起来之后，按 `DEPLOY.md` 把 `system_files/` 里的内容放进根文件系统
（设备档案、systemd 服务、脚本、udev 规则、zram 配置）。

---

## 4. 首次启动与调试

**串口控制台**：USB 插入后 PC 出现一个 ACM 串口（`COM<n>`，115200 8N1），
登录 `armada` / `armada`（sudo 同密码）。

**网络**：`usb0` = `192.168.137.2/24`，PC 侧用 ICS（Windows 网络共享）提供 `192.168.137.1`：

```bash
ssh armada@192.168.137.2
```

**无 USB 启动**：`dist/armada-boot-a31-nousbhang.img` 已修复"必须插线才能开机"的问题
（initramfs 只在 UDC 状态为 configured 时才把 stdio 接到 `ttyGS0`）。

---

## 5. 救援与回滚

| 情况 | 处理 |
|---|---|
| 新 boot 起不来 | 进 fastboot，刷回 `dist/armada-boot-a31-nosusp.img` |
| 想回 Android | `fastboot set_active b` + `fastboot reboot`（若 Android 在 slot b） |
| 频繁重启掉到 Android | A/B slot 的 `slot-retry-count` 用尽；`fastboot set_active a` 重置 |
| 完全黑砖 | EDL（9008）模式用 firehose 工具恢复原厂分区（需要备份） |

**回滚命令**：

```bash
fastboot flash boot_b dist/armada-boot-a31-nosusp.img
fastboot set_active b    # 或 a，看 Android 在哪一槽
fastboot reboot
```

---

## 6. 双系统布局（进阶，可选）

开发机实际使用的布局（保留 Android userdata，把 Linux 放 sda13）：

1. 先按官方流程装好 Armada（boot_b + userdata）；
2. 用 initramfs 的 repart 逻辑把 userdata 尾部切出独立的 `armada` 分区（92 GB）；
3. Android 的 userdata 缩到 16 GB（sda12）；
4. Linux 从 sda13 启动，Android 保持 slot b 可用。

> 这个布局需要改动分区表（GPT），**风险高于官方流程**；
> 没有特殊需要（保留 Android 数据）时请使用官方流程。