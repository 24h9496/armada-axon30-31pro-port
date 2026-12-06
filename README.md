# Armada on ZTE Axon 30 Pro

去年冬天开始把 Armada（ARM64 的 SteamOS 风格系统）挪到 Axon 30 Pro 上，现在这台机器能当掌机用。
仓库里是我们自己走的流程、写过的补丁和能直接刷的镜像。Axon 30 和 31 是同一块主板
（P875A02，SM8350），所以两个型号的机子都能用。

文档是边做边记的，难免有错，刷机前请先看明白再动手，并且**一定备份**。我们的备份盘结构
在 `docs/FIRST-START.md` 里有例子。

## 从哪读起

- `docs/FIRST-START.md`：从原厂 Android 到 Linux 的完整过程，包括解锁、备份、EDL 救砖、
  rootfs 到底是怎么写进去的。
- `docs/UFS.md`：UFS 的分区是怎么排的、怎么格式化、怎么重排分区。
- `docs/SERIAL.md`：串口是怎么来的（USB gadget），卡住时怎么排查。
- `docs/BUILD.md`：内核、设备树、initramfs、boot 镜像怎么从源码构建出来。
- `docs/INSTALL.md`：装系统、刷机、槽位、回滚。
- `docs/DEPLOY.md`：刷完之后设备里要放哪些服务、脚本、固件。
- `docs/SUMMARY-2026-12-06.md`：当前进度，哪些能用、哪些还没搞定。

## 最快的一条路

```bash
# 1. 干净装 Armada（官方包 P875A02-Armada/，boot 进 boot_b，rootfs 进 userdata）
fastboot flash boot_b boot.img
gzip -dc rootfs.img.gz > rootfs.img && fastboot flash userdata rootfs.img
fastboot reboot

# 2. 换成我们修过的 boot（不插 USB 也能正常开机）
fastboot flash boot_b dist/armada-boot-a31-nousbhang.img

# 3. 进系统后按 docs/DEPLOY.md 把 system_files/ 放进去
```

## 包里有什么

```
docs/           上面那些文档
dist/           能直接刷的 boot 镜像 + SHA256
initrd/         initramfs 的 /init 和打包脚本
kernel-src/     面板驱动、stub codec、vendor SWR 驱动（音频移植的底稿）
kernel-patches/ 内核补丁（面板、内建 DTB、DSC、DAPM 容错）
dts/            板级设备树
config/         内核配置片段
system_files/   设备档案、固件、脚本、systemd 服务
tools/          mkbootimg 等小工具
apply.py        一次性把上面的东西铺进 Armada 源码树
```

## 现在能用的

显示、触摸（用久了会失灵，有自重置脚本）、GPU、Game Mode 和 KDE 双会话、Steam 加 ARM64
Proton、USB 网络、USB 串口控制台、zram。音频还没出声——DSP 那边卡在 vendor 的 AFE 参数，
进度和结论都写在 `docs/SUMMARY-2026-12-06.md` 里，没藏着。

## 几个容易踩的坑

- 别刷 `abl_a/abl_b`（`sde8`/`sde34`）和 `xbl`，刷了直接变砖，救不回来。
- 这台机器的 ABL 不支持 `fastboot boot`，只能 `flash`。
- 改了 DTS 一定要先删 `arch/arm64/kernel/a31-builtin-dtb.o` 再编 `Image.gz`，
  不然镜像里还是旧 DTB。
- USB3 别开（QMP PHY 在主线还没通，开了整机没 USB）。GPU 降频的两档 OPP 会开机挂起，
  保持单档 840MHz。

## 许可

文档、脚本、DTS、工具是我们自己写的，MIT。`kernel-src/sound/soc/qcom/a31vendor/` 是从
Qualcomm vendor 树拷过来做移植参考的，保持它原来的许可（GPL-2.0），不跟着 MIT 走。
仓库里没有分发任何专有固件，怎么从自己的机器上提取写在 `docs/DEPLOY.md` 里。详见 `LICENSE`。