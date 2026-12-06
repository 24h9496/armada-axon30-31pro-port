# Armada → ZTE Axon 30 Pro（SM8350 / P875A02）

把 **Armada**（ARM64 SteamOS 风格游戏系统）移植到 **ZTE Axon 30 Pro / 31 Pro**
（同一主板，SM8350 "lahaina"）的完整包：可复现的构建、安装、部署教程 + 可分发的文件。

> Axon 30 Pro 与 31 Pro 共用主板，本移植对两者通用。

## 教程

| 文档 | 内容 |
|---|---|
| [docs/BUILD.md](docs/BUILD.md) | 从源码构建内核、设备树、initramfs、boot 镜像 |
| [docs/INSTALL.md](docs/INSTALL.md) | 分区、刷机、槽位、救援（含干净安装流程） |
| [docs/DEPLOY.md](docs/DEPLOY.md) | 设备侧部署：服务、脚本、固件、会话 |
| [docs/SUMMARY-2026-12-06.md](docs/SUMMARY-2026-12-06.md) | 当前状态：已验证能力、未完成项、技术结论 |
| [PORT-NOTES.md](PORT-NOTES.md) | 技术报告：取证、决策、风险 |
| [BUILD-RESULTS.md](BUILD-RESULTS.md) | 构建与校验实测记录 |

## 快速开始（三步）

```bash
# 1. 安装干净的 Armada（官方发布包：P875A02-Armada/）
fastboot flash boot_b boot.img
gzip -dc rootfs.img.gz > rootfs.img && fastboot flash userdata rootfs.img
fastboot reboot

# 2. 刷入本移植的最新 boot 镜像（含无 USB 启动修复）
fastboot flash boot_b dist/armada-boot-a31-nousbhang.img

# 3. 启动后按 docs/DEPLOY.md 部署设备文件（system_files/）
```

## 目录

```
armada-axon30pro-port/
├── docs/                     教程（BUILD / INSTALL / DEPLOY / SUMMARY）
├── dist/                     可分发 boot 镜像 + SHA256
├── initrd/                   initramfs 的 /init 与构建脚本
├── kernel-src/               面板驱动、stub codec、vendor SWR 驱动（移植参考）
├── kernel-patches/           内核补丁（2100~2102、2200）
├── dts/                      板级设备树（sm8350-zte-*）
├── config/                   内核配置片段
├── files/packages/…          steamos-manager 设备描述
├── system_files/             设备档案、固件、脚本、systemd 服务
├── tools/                    mkbootimg_v3.py 等构建/校验工具
└── apply.py                  一键应用（幂等）
```

## 应用移植补丁

```bash
python3 armada-axon30pro-port/apply.py <armada-main> armada-axon30pro-port
```

输出会列出每一项改动；重复执行不会二次修改（幂等）。

## 当前已验证能力

| 子系统 | 状态 |
|---|---|
| 显示（RM692E1 1080×2400） | ✅ |
| 触摸（GT9897，含面板断电恢复） | ✅ |
| GPU（Adreno 660，840 MHz） | ✅ |
| Game Mode / KDE 双会话 | ✅ |
| Steam + ARM64 Proton（cachyos 11） | ✅ |
| USB 网络（NCM + PC ICS 上网） | ✅ |
| USB 串口控制台 | ✅ |
| zram 12G / 8 核调度 | ✅ |
| 音频（内置扬声器/耳机） | ❌ DSP 路径卡在 vendor AFE 参数（见 SUMMARY） |
| WiFi | ⚠️ BDF 已修，认证超时 |
| 蓝牙音频 | ⚠️ QCA 握手超时 |
| 视频硬解 / 相机 | ❌ 缺固件/驱动 |

## 关键事实速查

| 项 | 值 |
|---|---|
| SoC / msm-id | SM8350 Lahaina，`0x19f` |
| 板级 compatible | `zte,p875a02` |
| 面板 | Visionox RM692E1，1080×2400，4-lane DSI，command mode + DSC |
| 触摸 | Goodix GT9897（i2c） |
| GPU | Adreno 660，OPP 单档 840 MHz |
| 引导 | Android bootimg **v3**；`fastboot boot` 不可用，只能 flash |
| 设备树 | 内核内建（`CONFIG_ARM64_A31_BUILTIN_DTB`） |
| 根文件系统 | ext4，官方流程在 `userdata`（sda12） |
| USB | USB2 HS（QMP USB3 未调通，勿开） |
| 救援 | `fastboot flash boot_b dist/armada-boot-a31-nosusp.img` |

## 铁律

1. **绝不刷 `abl_a/abl_b`（sde8/sde34）与 `xbl_a/b`**；
2. 刷机前确认有可回滚镜像；
3. 改 DTS 后必须 `rm -f arch/arm64/kernel/a31-builtin-dtb.o` 再编 `Image.gz`；
4. 串口控制台：USB ACM（115200，`armada`/`armada`）。