# 构建与验证实测

> 由 `tools/collect-results.py` 自动生成，数字全部来自本次构建产物。
> 环境：WSL2 Ubuntu 24.04，x86_64 交叉编译 aarch64，14 核。

## 一、内核包

| 项 | 值 |
|---|---|
| 产物 | `armada-kernel-7.2.6.tar.zst` |
| 体积 | 44.4 MB |
| sha256 | `bbbc642b1b00775ecb0e01c1532596c0…` |
| Image | 74.5 MB，sha256 `bfccc3d085c0d887…` |
| 内核版本 | `7.2.6` |
| 编译出的模块 | 1616 个 `.ko` |
| 面板驱动编进内核 | ✅ `panel-zte-rm692e1` 在 modules.builtin |
| 内建 DTB 目标已编译 | ✅ `a31-builtin-dtb.o` |
| DRM/MSM built-in | ✅ |

### 落地的关键配置

| CONFIG | 值 |
|---|---|
| `CONFIG_ARM64_A31_BUILTIN_DTB` | `y` |
| `CONFIG_ARM64_A31_BUILTIN_DTB_PATH` | `"arch/arm64/boot/dts/qcom/sm8350-zte-axon30pro.dtb"` |
| `CONFIG_DRM_PANEL_ZTE_RM692E1` | `y` |
| `CONFIG_DRM_MIPI_DSI` | `y` |
| `CONFIG_DRM_MSM` | `y` |
| `CONFIG_SM_GPUCC_8350` | `y` |
| `CONFIG_PINCTRL_SM8350` | `y` |
| `CONFIG_TOUCHSCREEN_GOODIX` | `y` |
| `CONFIG_BATTERY_QCOM_BATTMGR` | `m` |

## 二、板级设备树

| 项 | 值 |
|---|---|
| 体积 | 88943 字节 |
| sha256 | `6bdeb451e23e7f9b…` |
| model | `"ZTE Axon 30 Pro"` |
| qcom,msm-id | `<0x19f 0x10000 0x19f 0x10001 0x19f 0x20000 0x19f 0x20001>` |
| qcom,board-id | `<0x05 0x00>` |

## 三、boot 镜像（可直接 `fastboot flash boot_b`）

| 项 | 值 |
|---|---|
| 文件 | `boot_b.img` |
| 体积 | 96.0 MB（补齐到 boot_b 分区大小） |
| sha256 | `35837cd40f4ed5a05f0608e793be95d8…` |
| magic / header | `ANDROID!` / v3 |
| header_size | 1580 |
| kernel 段 | 22.0 MB，gzip=✅ |
| kernel 段追加数据 | 0 字节（应为 0） |
| ramdisk 段 | 48.8 MB |
| Image 解压后 | 74.5 MB |
| 内嵌 FDT | 3 个 |
| 内嵌 DTB 与板级 DTB 一致 | ✅ |

### cmdline

```
ostree=/ostree/boot.1/default/34d7969129f068943c4e123a35bc6e25680bdfb4f24d274d56333824a20bc988/0 root=UUID=6c512adc-c48e-434b-9f36-d7a016a7edd5 rw boot=UUID=24f4f3d0-4a5c-429d-9490-4b7a819b7d7c rootwait console=tty0 quiet loglevel=3 allow_mismatched_32bit_el0 fw_devlink.strict=1 pcie_ports=compat psi=1 cgroup_disable=pressure cgroup.memory=nokmem,nosocket cpufreq.default_governor=schedutil swiotlb=8192 rootflags=subvol=/root,noatime,compress=zstd:1
```

## 四、QEMU 冒烟测试（门控验证）

在 `qemu-system-aarch64 -M virt` 上启动同一个内核镜像，验证两件事：
内核镜像本身可引导；「内建 DTB 接管」不会在非 SM8350 设备上误触发。

| 项 | 值 |
|---|---|
| 启动到 Booting Linux | ✅ |
| Machine model | `linux,dummy-virt`（virt 的树，说明**没有**被接管） |
| 出现 panic | 否 |
| 日志 | `qemu-boot.log`（45922 字节） |

## 五、固件（全部从本机 stock `modem_a` 只读取证）

共 76 个文件，42.5 MB，放在 `system_files/usr/lib/firmware/qcom/sm8350/`。

| 处理器 | .mdt | 分片 | ELF LOAD 段 | jsn | 判定 |
|---|---|---|---|---|---|
| adsp | ✅ | 26 | 25 | adspr.jsn, adspua.jsn | ✅ |
| cdsp | ✅ | 16 | 15 | cdspr.jsn | ✅ |
| slpi | ✅ | 24 | 23 | slpir.jsn, slpius.jsn | ✅ |

`battmgr.jsn`（ADSP 电量管理器）：✅

> 分片数比 LOAD 段多 1 个是正常的 —— 多出来的是 hash 段。
> `modem`（83 MB）**刻意没有并入**：游戏设备没有蜂窝场景，需要时从
> stock 同一目录取 `modem.mdt + modem.b00..b27`，并把 DTS 的 `&mpss` 打开。

## 六、用户空间脚本校验

```
bash -n 通过：device-env / armada-bootimg-update / make-bootimg.sh / build-kernel.sh
device-env 以 model='ZTE Axon 30 Pro' 解析结果：
  ARMADA_DEVICE_ID=zte-axon30pro   ARMADA_SOC_CLASS=SM8350
  ARMADA_PANEL_ORIENTATION=right   ARMADA_GAMESCOPE_FAKE_OUTPUT_MM=68x151
  ARMADA_LITTLE_CORES=0-3  BIG=4-7  PRIME=7  GPU_STOCK_MAX_MHZ=840
bootimg-args：--pagesize 4096 --header_version 3 --os_version 12.0.0
              ARMADA_BOOTIMG_APPEND_DTBS=0  ARMADA_CMDLINE_MAX=1535
```

## 七、没能验证的（必须上机）

- 面板是否点亮（DSC 双 slice 的时序）
- Adreno 660 是否正常上电、能否到 840 MHz
- 触摸是否上报
- ADSP / CDSP / SLPI 是否启动、电量是否可读、传感器是否出现
- ostree 部署能否在 btrfs 上挂起
