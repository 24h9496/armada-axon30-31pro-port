# Armada → ZTE Axon 30 Pro 移植技术报告

> 生成时间：2026-11-27
> 目标：把 Armada（ARM64 SteamOS 风格游戏系统）移植到 ZTE Axon 30 Pro（SM8350 / Lahaina）
> 约束：**不刷机**。本报告的全部结论来自对设备、stock 分区与 Armada 镜像的只读取证。
> 基线：`armada-main`（20261010 镜像同源，内核 7.2.6）

---

## 一、结论先行

| 问题 | 结论 |
|---|---|
| 能不能移植？ | **能**，内核层差三个补丁：面板驱动、内建 DTB、DSC 多 slice 回移 |
| 最大的坑是什么？ | **DTB 传递**。stock ABL 只会喂 Android downstream 设备树，主线用不了 |
| 第二大的坑？ | **DSC slice 打包**。7.2.6 把「一个包几个 slice」写死成 1，我们的面板要 2 |
| Armada 现成的 boot 流程能用吗？ | **不能**。那是给 ROCKNIX ABL 的 v0 镜像，本机必须走 v3 |
| 内核要动多少？ | 3 个补丁（面板驱动 728 行、内建 DTB 243 行、DSC 回移 88 行）+ 一段 config |
| rootfs 要动多少？ | 1 个设备配置、1 个 SoC 索引、1 份固件、bootimage 几何 |
| 还缺什么？ | 声音、视频硬解、modem/cdsp、WiFi 的 hw2.1 固件（详见第七节） |

**一句话**：内核与用户空间都已按本机实测打通到「可构建」，剩下的都是不刷机就验证不了的部分。

---

## 二、设备与启动链（全部实测）

### 2.1 身份

```
机型        ZTE Axon 30 Pro（A2021 / A2022H，板号 P875A02）
SoC         SM8350 / Lahaina
qcom,msm-id 0x19f (= 415)
board-id    0x5   ← 由 stock ABL 实际选中的 DTBO 反推
当前系统    Ubuntu 25.10 + 自编 7.3.0（boot_b）
```

### 2.2 boot_b 的真实格式（决定性）

```
magic           ANDROID!
header_version  3          ← 不是 Armada 的 v0
page_size       4096
kernel_size     13,589,457  (gzip 后的 Image)
ramdisk_size    1,001,649
kernel_addr     无（v3 没有地址字段）
DTB 段          无（v3 没有；实测 kernel 段解压后 0 字节追加数据）
```

### 2.3 stock vendor_boot_b / dtbo_b

```
vendor_boot_b   VNDRBOOT v3
  基 DTB        model = "Qualcomm Technologies, Inc. Lahaina V2.1 SoC"
                compatible = "qcom,lahaina"
                qcom,msm-id  = [0x19f 0x20001, 0x1c8 0x20001, 0x1f5 0x20001]
                qcom,board-id = [0x0 0x0]

dtbo_b          DTBO v2，53 个 overlay
  ABL 选中      androidboot.dtbo_idx=41
  该 overlay    model = "Qualcomm Technologies, Inc. Lahaina MTP v2.1"
                qcom,board-id = [0x5 0x0]     ← 本机 board-id
```

`androidboot.dtb_idx=0` 说明：**ABL 在 boot 镜像里按 msm-id 找不到匹配项时回落到 0 号 DTB**。
本机现在能启动，只是因为镜像里只有一颗 DTB。

---

## 三、最关键的一条：DTB 到底怎么进内核

### 3.1 现状机制（在本机已跑通，必须继承）

上一轮移植在 7.3.0 里加了一条自定义配置：

```kconfig
CONFIG_ARM64_A31_BUILTIN_DTB=y
CONFIG_ARM64_A31_BUILTIN_DTB_PATH="arch/arm64/boot/dts/qcom/sm8350-zte-p875a02.dtb"
```

实现（`arch/arm64/kernel/a31-builtin-dtb.S` + `setup.c`）：

1. `.incbin` 把编译好的 DTB 塞进内核 `.rodata`；
2. 启动时 `fdt_open_into()` 拷进 `static u8 a31_fdt[SZ_1M]`；
3. 从 bootloader 的树里**只继承** `/chosen`（`bootargs`、`initrd-start/end`、`kaslr-seed`、`rng-seed`）和 `/memory` 的 `reg`；
4. 内核此后用内建树，bootloader 那棵弃用；
5. 同一 `#ifdef` 里还发一次 Gunyah/Haven 看门狗 SMC —— **不发的话手机约 10 秒复位**。

**证据链**（不是推测）：

- 解开 boot_b 的 kernel 段（gzip → 37.2 MiB Image），发现两个 FDT 魔数，第一个 `totalsize=90113`，与本机 `.dtb` 大小完全一致；
- 设备运行中 `/sys/firmware/fdt` 的 `totalsize` 恰好 **1048576 = 1 MiB**，正是 `a31_fdt[SZ_1M]` 这块缓冲；
- `/sys/firmware/devicetree/base/model` = 我们的机型串，而 `qcom,msm-id` **缺失** —— 因为内建树里本来就没有这两个属性。

### 3.2 移植时必须改的一点

Armada 的 7.2.6 内核服务 **27 台设备**。如果把内建 DTB 做成无条件覆盖，其它设备的设备树全会被替换。

所以本移植把它改成**按机型门控**：

```c
static const char * const a31_boot_dt_compat[] = { "qcom,lahaina" };

/* bootloader 根 compatible 命中才接管；否则完全不动 */
if (dt_virt && a31_boot_dt_is_downstream(dt_virt)) { ... }
```

只有 SM8350 的手机会命中 `qcom,lahaina`；其它板子照旧用自己的树。
看门狗 SMC 也只在真正接管后才发（`a31_have_builtin`）。

### 3.3 顺带给 DTB 补上身份

即使将来改回「DTB 放进 boot 镜像」路线，也应当能被子 BL 选中，所以 DTB 里补上了实测值：

```dts
qcom,msm-id = <0x19f 0x10000>, <0x19f 0x10001>, <0x19f 0x20000>, <0x19f 0x20001>;
qcom,board-id = <0x5 0>;
```

---

## 四、boot 镜像几何：为什么必须改成 v3

Armada 原设置（给 ROCKNIX ABL 用的）：

```
--base 0x10000000 --pagesize 2048
--kernel_offset 0x00008000  → kernel  加载地址 0x10008000
--ramdisk_offset 0x06000000 → ramdisk 加载地址 0x16000000
--header_version 0
```

问题在于 **0x10000000 不是 DDR**：本机内存节点是 `memory@80000000`，SM8350 的 DRAM 从 0x80000000 起。
遵守 header 地址的 ABL 会把内核搬到 DDR 之外。

而实测能启动的是 **v3**（无地址字段、4096 页、不追加 DTB）。因此本移植：

```sh
ARMADA_BOOTIMG_ARGS="--pagesize 4096 --header_version 3 --os_version 12.0.0"
ARMADA_BOOTIMG_APPEND_DTBS=0
```

并且给 `post_process/make-bootimg.sh` 与 `armada-bootimg-update` 都加了开关：
v3 没有 DTB 段，`gzip(Image)` 后面再拼 DTB 会被解压器当成压缩流的一部分。

> 这条改动用的是本机**已验证可启动**的几何，不是猜的。

---

## 五、7.2.6 对 SM8350 的支持面（逐项实测）

| 组件 | 7.2.6 状态 | 处理 |
|---|---|---|
| `gcc-sm8350` | 有，且 defconfig 已 `=y` | 无需动 |
| `gpucc-sm8350` | 有，defconfig `=m` | 强制 `=y`（DRM_MSM built-in，GPU 电源域必须先就绪） |
| `videocc-sm8350` | 有源码，defconfig 未设 | 设 `=y` |
| **`dispcc-sm8350`** | **不存在** | dispcc 由 `dispcc-sm8250.c` 以 `qcom,sm8350-dispcc` 兼容名接管，`SM_DISPCC_8250` 已 `=y` |
| `camcc-sm8350` | 不存在 | 相机不可用，本移植不需要 |
| `pinctrl-sm8350` | 有源码，defconfig 未设 | 设 `=y` |
| `qnoc-sm8350` | 有，defconfig 已 `=y` | 无需动 |
| Adreno 660 (`a6xx`) | 有，`qcom,adreno-660.1` | DRM_MSM `=y` 已覆盖 |
| **`iris`（视频硬解）** | **7.2.6 的 sm8350.dtsi 里没有该节点**（7.3.0 才有） | DTS 里删掉 `&iris` 引用并注明；视频硬解本次缺失 |
| **DSI 的 DSC 多 slice** | **写死 `slice_per_pkt = 1`**（源码注释里明写「只支持 1」，并留了 TODO） | 回移 7.3.0 的机制（补丁 2102）；不回移的话 2-slice 面板收到的压缩帧包边界是错的 |
| 音频机器驱动 | `sm8250.c`（`SND_SOC_SM8250=m`）+ WCD938x | 沿用 |
| 远端处理器 | `QCOM_Q6V5_PAS=m` | 沿用 |
| 充电/电量 | 无 `qcom_smb5`/`qcom_fg`，改由 `BATTERY_QCOM_BATTMGR=m` 走 ADSP | 新增 |
| 面板 | **需移植**（`panel-zte-rm692e1`） | 本移植补丁 2100 |

`CONFIG_DRM_PANEL_ZTE_RM692E1` 依赖 `BACKLIGHT_CLASS_DEVICE`（Armada 已 `=y`）与 DSC helper（已 `=y`），补丁里显式 `select`。

---

## 六、改动清单（16 项）

### 内核（2 补丁 + 3 文件 + 1 config）

| 文件 | 说明 |
|---|---|
| `packages/kernel/patches/2100-drm-panel-add-zte-rm692e1.patch` | 新增面板驱动 3 个文件 + Kconfig/Makefile 条目 |
| `packages/kernel/patches/2101-arm64-builtin-dtb-for-downstream-abl.patch` | 内建 DTB 接管（按机型门控）+ Gunyah 看门狗 + Kconfig/Makefile/setup.c |
| `packages/kernel/patches/2102-drm-msm-dsi-slice-per-pkt.patch` | 回移 7.3.0 的「一个包多个 DSC slice」+ `MIPI_DSI_MODE_DSC_ALL_SLICES_IN_PKT` |
| `packages/kernel/patches/series` | 追加上述三项 |
| `packages/kernel/dts/sm8350-zte-axon30pro.dts` | 主 DTS（补 msm-id/board-id、机型串、去掉 `&iris`） |
| `packages/kernel/dts/sm8350-a31-audio.dtsi`、`-audio-codecs.dtsi` | 音频拓扑（沿用） |
| `packages/kernel/config/armada-kernel.config.overrides` | SM8350 配置块 |
| `packages/kernel/scripts/build-kernel.sh` | `Image dtbs modules` → `dtbs Image modules`（内建 DTB 需要先有 .dtb） |

### 用户空间（8 项）

| 文件 | 说明 |
|---|---|
| `system_files/usr/lib/armada/devices/zte-axon30pro.conf` | 设备档案（旋转 right、物理尺寸 68x151） |
| `system_files/usr/libexec/armada/device-env` | model → profile 映射 + SM8350 CPU 拓扑/GPU 上限 840 MHz |
| `system_files/usr/lib/armada/supported-dtbs` | 追加 `sm8350-zte-axon30pro` |
| `packages/steamos-manager/devices/sm8350.toml` | `dt.compatible = "zte,p875a02"` |
| `system_files/usr/lib/firmware/qcom/sm8350/*` | 76 个固件（42.5 MB）：adsp 全套 + cdsp + slpi + `battmgr.jsn`，全部从本机 stock `modem_a` 只读取证 |
| `system_files/usr/lib/armada/bootimg-args` | v3 几何 + 关掉 DTB 追加 + cmdline 上限 1535 |
| `post_process/make-bootimg.sh` | 尊重 `ARMADA_BOOTIMG_APPEND_DTBS` |
| `system_files/usr/libexec/armada/armada-bootimg-update` | 同上（设备端重生成路径） |

---

## 七、已知缺口（都是「有证据的缺」，不是猜测）

| 缺口 | 原因 | 影响 | 怎么补 |
|---|---|---|---|
| **声音** | 沿用本机 Ubuntu 现状：`--- no soundcards ---`，SoundWire 上的 codec 不响应 | 无音频 | 需要 ADSP 音频子系统（Q6AFE/Q6ASM）+ WCD938x SoundWire 调试，独立课题 |
| **视频硬解** | 7.2.6 无 `iris` 节点（7.3.0 才有） | 无 H.264/HEVC/VP9 硬解 | 把 7.3.0 的 iris 支持回移到 7.2.6 |
| **modem** | **刻意关掉**：游戏设备没有蜂窝场景，而 modem 固件整套 83 MB | 无蜂窝 | stock `modem_a` 里有全套 29 个文件；把 DTS 的 `&mpss` 改回 `okay` + `modem.mdt`，并把 blob 放进包即可 |
| **WiFi** | 本机是 WCN6855 **hw2.1**；Armada 镜像只有 `ath11k/WCN6855/hw2.0/*`；而且这台机器用的是 per-unit 校准 `bdwlan.e01..e0f`（在 stock `modem_a` 里），通用 `board-2.bin` 未必适配 | 无 WiFi | 需要 hw2.1 固件 + 从 `bdwlan.e*` 生成对应的 board data，属于要上机试的部分 |
| **相机** | 7.2.6 无 camcc-sm8350 | 无相机 | 不属本次范围 |
| **触摸** | 依赖 Armada 自带的 goodix DT 覆盖补丁（series 里有 0054/0054a/0054b） | 应可用，未上机验证 | 上机验证 |

> **已经补上的（2026-11-27 15:50 这一轮）**
>
> 之前 DTS 里 `&cdsp` / `&slpi` / `&mpss` 三个 remoteproc 都写着 `*.mbn`，
> 而 Qualcomm 这套固件是**分片形式**（`xxx.mdt` + `xxx.b00..bNN`）——
> 名字对不上，等于这三个处理器从来没起来过（`adsp` 之所以能用，是因为它写的正好是 `.mdt`）。
>
> 这一轮从 stock `modem_a`（FAT16 固件分区，只读挂载）取出了：
>
> - `cdsp.mdt + cdsp.b00..b15` + `cdspr.jsn`（5.7 MB）
> - `slpi.mdt + slpi.b00..b23` + `slpir.jsn` / `slpius.jsn`（6.3 MB）
> - `battmgr.jsn`（ADSP 电量管理器用）
>
> 并把 DTS 改成 `.mdt`，同时把 `&mpss` 显式关掉。**传感器（SSC 跑在 SLPI 上，Armada 的 `libssc` 需要它）因此才有戏。**

---

## 八、安装路径（**本次不执行**）

设备没有 microSD，boot 分区是 `boot_b`（96 MB Android boot image）。Armada 的「整盘镜像」模型不能直接 `dd` 进去，需要一次改造：

### 8.1 分区映射

| Armada 镜像 | 本机 | 做法 |
|---|---|---|
| p1 FAT32（`/KERNEL`） | 无对应 | **不用**；KERNEL 直接进 `boot_b` |
| p2 ext4（`/boot`：loader/entries + vmlinuz + initramfs + dtb） | 无空闲分区 | 改成 **root 上的普通目录** `/boot`，cmdline 去掉 `boot=UUID=` |
| p3 btrfs（`root` 子卷） | `userdata` 118 GB ext4 | 格式化为 btrfs，重建 `root` 子卷，写入 ostree 部署 |

### 8.2 需要额外做的适配（尚未实现）

1. **去掉独立 `/boot`**：BLS 里 `options` 有 `boot=UUID=<ext4>`，要删掉；
2. **`armada-bootimg-update` 找不到 ESP**：它要求 `/boot/efi` 是挂载点（FAT），本机没有 ESP，会在启动链里报错 —— 需要在 A31 档案里禁用该服务，改由 PC 端 `fastboot flash boot_b`；
3. **首次部署**：把新构建的 `disk.raw` 的 p3 子卷内容 rsync 到 `userdata`（btrfs），或直接用 `ostree` 部署目录树；
4. 刷入后 `boot_b` 里必须是本次构建产出的 `KERNEL`（v3 头、cmdline 带 `ostree=`）。

### 8.3 回滚（现成）

```
C:\Users\na\Desktop\a31pro linux\fastboot-restore-20261127\
  boot_b.img / dtbo_b.img / vbmeta_b.img / rootfs-base.tar.zst
```

`boot_b.img` 是当前能启动的 Ubuntu 镜像；rootfs 30 GB 以内可整体还原。
**只要不格式化 userdata，回滚就是一条 `fastboot flash boot_b` 的命令。**

---

## 九、风险清单

| 风险 | 概率 | 后果 | 缓解 |
|---|---|---|---|
| 内建 DTB 在 7.2.6 上行为不同（fdt_open_into 尺寸/属性继承） | 低 | 白屏/不启动 | 与 7.3.0 同源实现；1 MiB 缓冲足够（DTB 89 KB） |
| v3 头 + 51 MB initramfs 超出 ABL 限制 | 低 | 不启动 | 当前镜像已是 v3；构建后核对 `kernel_size`/`ramdisk_size` |
| Gunyah 看门狗时序 | 低 | 约 10 秒复位 | 保留 `early_initcall` 原文 |
| `dispcc-sm8250` 对 SM8350 的 PLL 配置不全 | 中 | 显示正常但部分刷新率/色彩不正常 | 上机后按 `dmesg` 与 DPU 时钟树核对 |
| btrfs 子卷/ostree 部署在手机上安装不完整 | 中 | 起不到桌面 | 先在 PC 上用 loop + qemu 验证 rootfs 可引导 |

---

## 十、复现方式

```bash
# 1. 取 armada-main（本仓库基线）
# 2. 应用移植
python3 armada-axon30pro-port/apply.py <armada-main> armada-axon30pro-port

# 3. 构建内核（约 20~40 分钟，x86_64 交叉编译）
cd <armada-main>/packages/kernel
WORK_DIR=/opt/armada/kbuild OUT_DIR=$PWD/out bash scripts/build-kernel.sh

# 4. 构建整机镜像（需要 podman + arm64 模拟）
just build-armada-image
```

内核构建与镜像构建的实测结果见 `BUILD-RESULTS.md`。