# 构建教程（BUILD）

从 Armada 源码树构建 A31 可用的内核、设备树、initramfs 和 boot 镜像。
所有命令都在 **Linux/WSL2 x86_64** 上执行（交叉编译 aarch64）。

---

## 0. 前提

| 组件 | 版本/说明 |
|---|---|
| 交叉编译器 | `aarch64-linux-gnu-gcc`（Ubuntu 24.04 的 13.3.0 实测可用） |
| 内核源码 | Armada 的 7.3.0 树（`packages/kernel` 拉下来的 `linux-7.3`） |
| 构建机内存 | ≥ 8 GB（`-j$(nproc)` 建议 8 线程以内） |
| 磁盘 | 编译树约 15 GB |

```bash
sudo apt install -y gcc-aarch64-linux-gnu gzip cpio lz4 zstd
```

---

## 1. 应用移植补丁

```bash
python3 armada-axon30pro-port/apply.py <armada-main> armada-axon30pro-port
```

它会：

- 复制面板驱动（`panel-zte-rm692e1*`）和 `a31-builtin-dtb.S`；
- 应用内核补丁（`kernel-patches/2100 2101 2102 2200`）；
- 写入板级设备树（`dts/sm8350-zte-p875a02.dts` 等）；
- 复制内核配置片段（`config/sm8350.config.fragment`）。

> 补丁基线是 **7.2.6 + Armada 已有 315 个补丁** 的树；不要对原始内核直接应用。
> 重新生成补丁见 `tools/gen-kernel-patches.py`。

---

## 2. 配置内核

```bash
cd <kernel-tree>
cat ../armada-axon30pro-port/config/sm8350.config.fragment >> .config
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig
```

关键配置项（片段里已含）：

```
CONFIG_ARM64_A31_BUILTIN_DTB=y     # 内建 DTB（绕过 stock ABL 只喂 Android DTB）
CONFIG_SND_SOC_MSM_STUB_CODEC=y    # DSP 音频试验用的 stub codec（无需则可关）
CONFIG_SND_SOC_QCOM=m
CONFIG_SOUNDWIRE=m
```

---

## 3. 构建内核 + DTB

```bash
# 重要：DTB 必须先编出来，Image 里用 .incbin 引用它
rm -f arch/arm64/kernel/a31-builtin-dtb.o
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- qcom/sm8350-zte-p875a02.dtb
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- Image.gz -j$(nproc)
```

产物：

```
arch/arm64/boot/Image.gz
arch/arm64/boot/dts/qcom/sm8350-zte-p875a02.dtb
```

> **坑**：改了 DTS 之后不 `rm -f arch/arm64/kernel/a31-builtin-dtb.o`，Image 里还是旧 DTB。
> 每次改 DTS 都要：删 `a31-builtin-dtb.o` + 重编 `Image.gz`。

---

## 4. 构建模块（可选）

```bash
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- modules -j$(nproc)
```

安装到 rootfs 的模块目录（版本串必须与设备 `uname -r` 相同）：

```bash
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
     INSTALL_MOD_PATH=/path/to/rootfs modules_install
```

> 只替换单个模块时（例如调试期），直接 `cp <mod>.ko` 到
> `/usr/lib/modules/7.3.0+/kernel/...` 覆盖同名文件，然后 `depmod -a` 并重启。
> 模块必须与运行内核同一构建（vermagic 一致）。

---

## 5. 构建 initramfs

```bash
armada-axon30pro-port/initrd/build-initramfs.sh \
    <base-initramfs.cpio.gz> dist/initramfs-a31.cpio.gz
```

- `<base>` 用 Armada 发布镜像里的 initramfs（或 `dist/` 里的现成文件）；
- 脚本替换 `/init`（设备识别、USB gadget、串口控制台、切换根）；
- 若存在 `repart/` 目录，会一起打进去（开机由 init 复制到 rootfs：ADSP 固件、WiFi BDF、脚本）。

`init` 的关键逻辑：

1. 创建 USB composite gadget（ACM 串口 + NCM 网卡），绑定 UDC；
2. **仅当有主机连接（UDC state = configured）时**才把 stdio 重定向到 `ttyGS0`，
   否则保持 `/dev/console`（无 USB 启动不会卡住）；
3. 等待 `sda13/sda12`，合并分区（repart 逻辑），挂载 rootfs；
4. 安装固件/脚本（`/repart`），`switch_root` 到 systemd。

---

## 6. 打包 boot 镜像

```bash
CM="console=ttyGS0,115200 loglevel=8 ignore_loglevel msm.vram=0 \
vt.global_cursor_default=0 pcie_aspm=off pcie_port_pm=off panic=0 \
console=tty0 loglevel=7 allow_mismatched_32bit_el0 psi=1 \
cpufreq.default_governor=schedutil"

python3 armada-axon30pro-port/tools/mkbootimg_v3.py \
    Image.gz dist/initramfs-a31.cpio.gz "$CM" dist/armada-boot-a31.img
```

- 输出是 **Android boot image v3**（4096 页、不追加 DTB、内建 DTB 由内核提供）；
- stock ABL 只接受 v3；`fastboot boot` 在本机 ABL 上无效，只能 `fastboot flash`。

---

## 7. 校验

```bash
sha256sum dist/*.img
# 与播放器/设备上的 md5/sha256 对一下
```

上机前先在 PC 上检查镜像头：

```bash
python3 - <<'PY'
import struct
d=open('dist/armada-boot-a31.img','rb').read(64)
print(d[:8], struct.unpack('<I', d[8:12])[0])   # ANDROID! + header_version=3
PY
```

---

## 8. 常见坑（都是实测踩过的）

| 坑 | 说明 |
|---|---|
| DTS 改了没重编 DTB | 先 `rm a31-builtin-dtb.o` 再 `make Image.gz` |
| USB3（QMP PHY + super-speed） | **不要开**：dwc3 起不来，整机无 USB；保持 USB2 HS |
| GPU 两级 OPP 升序 | 开机挂起；保持单档 840 MHz |
| `fastboot boot` | 本机 ABL 不支持，只能 `flash` |
| 模块版本 | 内核与 .ko 必须同一构建；换内核后所有模块要重装 |
| 串口/网络 | 串口 = `ttyGS0`（USB ACM）；网络 = `usb0`（192.168.137.2） |