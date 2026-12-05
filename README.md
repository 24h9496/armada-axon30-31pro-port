# Armada → ZTE Axon 30 Pro（SM8350 / P875A02）

把 Armada（ARM64 SteamOS 风格系统，内核 7.2.6）移植到 ZTE Axon 30 Pro 的完整移植包。
包含可复现的补丁、设备档案、固件与文档。**没有刷机**，所有结论来自只读取证与本地构建。

> 详细取证过程与决策依据见 [PORT-NOTES.md](PORT-NOTES.md)。
> 构建实测结果见 [BUILD-RESULTS.md](BUILD-RESULTS.md)。

---

## 一分钟理解

Armada 的整机镜像本来不是给手机用的。这台手机有两个硬约束：

1. **stock ABL 只喂 Android downstream 设备树** —— 主线内核拿到那棵树等于没有显示驱动。
   解决：沿用本机已经跑通的「内建 DTB」机制，但**按机型门控**，不影响 Armada 其它 27 台设备。
2. **stock ABL 只认 Android boot image v3** —— Armada 默认是给 ROCKNIX ABL 的 v0，
   而且它的加载地址 `0x10000000` 在 SM8350 的 DDR（`0x80000000` 起）之外。
   解决：改 v3 头 + 不追加 DTB。

其余就是常规移植：面板驱动、SM8350 时钟/pinctrl 配置、设备档案、ADSP 固件。

---

## 目录

```
armada-axon30pro-port/
├── apply.py                     ← 一键应用（幂等）
├── PORT-NOTES.md                ← 技术报告：取证、决策、风险、安装方案
├── BUILD-RESULTS.md             ← 构建与校验实测
├── kernel-src/                  ← 面板驱动源码（补丁的源）
│   ├── arch/arm64/kernel/a31-builtin-dtb.S
│   └── drivers/gpu/drm/panel/panel-zte-rm692e1{,-cmds.h,-seq.h}
├── kernel-patches/              ← 生成好的内核补丁
│   ├── 2100-drm-panel-add-zte-rm692e1.patch
│   └── 2101-arm64-builtin-dtb-for-downstream-abl.patch
├── dts/                         ← 板级设备树
│   ├── sm8350-zte-axon30pro.dts
│   └── sm8350-a31-audio{,-codecs}.dtsi
├── config/sm8350.config.fragment ← 内核配置片段
├── files/packages/…             ← steamos-manager 的 sm8350.toml
├── system_files/…               ← 设备档案 + 固件（76 个：adsp + cdsp + slpi + battmgr.jsn，42.5 MB）
└── tools/
    ├── gen-kernel-patches.py    ← 从源码重新生成两个内核补丁
    └── make-dts.py              ← 从 7.3.0 的 bring-up DTS 重新生成板级 DTS
```

---

## 应用

```bash
git clone <armada-main>            # 或直接用本机已有副本
python3 armada-axon30pro-port/apply.py <armada-main> armada-axon30pro-port
```

输出会列出每一项改动；重复执行不会二次修改（幂等）。

### 内核补丁的生成基线

两个内核补丁是**在「7.2.6 + Armada 既有 315 个补丁」的树上**生成的，不是对着原始内核生成的 ——
因为 Armada 自己的面板补丁早就改过 `drivers/gpu/drm/panel/Kconfig` 与 `Makefile`。
重新生成：

```bash
# 1. 造基线树
mkdir base && tar -xf linux-7.2.6.tar.xz -C base --strip-components=1
cd base && while read -r p; do case "$p" in 2100-*|2101-*) continue;; esac;
  [ -f "$PATCHDIR/$p" ] && patch -p1 -F0 --forward -s < "$PATCHDIR/$p"; done < series

# 2. 生成
python3 armada-axon30pro-port/tools/gen-kernel-patches.py \
        armada-axon30pro-port ./base <armada-main>/packages/kernel/patches
```

---

## 构建内核

```bash
cd <armada-main>/packages/kernel
WORK_DIR=/path/to/kernel-build OUT_DIR=$PWD/out bash scripts/build-kernel.sh
```

产出 `out/armada-kernel-7.2.6.tar.zst`（+ `.sha256`），内部布局：

```
lib/modules/7.2.6/vmlinuz
lib/modules/7.2.6/dtb/qcom/*.dtb        ← 含 sm8350-zte-axon30pro.dtb
lib/modules/7.2.6/kernel/…
```

x86_64 上需要 `aarch64-linux-gnu-gcc`；脚本会自动交叉编译。

> 注意：脚本里把 `make Image dtbs modules` 改成了 `make dtbs Image modules`。
> 因为 `a31-builtin-dtb.S` 用 `.incbin` 引用编译好的 DTB，DTB 必须先存在。

---

## 产出 boot 镜像

```bash
bash <this-dir>/tools/build-bootimg.sh
```

用本次构建的 `Image` + 发布镜像里的 `initramfs-7.2.6.img` 与 BLS cmdline，
打成 v3 头（4096 页、不追加 DTB）的 `boot_b.img`，补齐到分区大小 96 MB。

---

## 关键事实速查

| 项 | 值 |
|---|---|
| SoC / msm-id | SM8350 / Lahaina，`0x19f`（415） |
| board-id | `0x5`（由 stock ABL 选中的 DTBO 反推） |
| 板级 compatible | `zte,p875a02` |
| 面板 | Visionox RM692E1，1080×2400，4-lane DSI，command mode + DSC |
| 触摸 | Goodix GT9897（i2c-gpio），Armada 已有 goodix DT 覆盖补丁 |
| 屏幕方向 | `right`（竖屏面板，横屏使用） |
| GPU | Adreno 660，OPP 上限 840 MHz |
| 启动分区 | `boot_b`（96 MB，Android boot image v3） |
| 设备树来源 | 内核内建（`CONFIG_ARM64_A31_BUILTIN_DTB`），按 `qcom,lahaina` 门控 |
| 回滚 | `fastboot flash boot_b fastboot-restore-20261127/boot_b.img` |

---

## 还没有的（都有证据，不是猜的）

声音、视频硬解（7.2.6 无 iris 节点）、WiFi（缺 WCN6855 hw2.1 固件 + per-unit 校准）、相机（无 camcc）。
`modem` 是**刻意关掉**的（83 MB 固件、无蜂窝场景），要用时开 `&mpss` 即可。
明细与补法见 PORT-NOTES.md 第七节。