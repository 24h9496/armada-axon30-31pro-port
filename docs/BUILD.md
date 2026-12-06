# 怎么把镜像构建出来

内核、设备树、initramfs、boot 镜像，全在 Linux/WSL 上交叉编译。我们是 WSL2 + Ubuntu 24.04，
`aarch64-linux-gnu-gcc` 13.3.0，没出过问题。

## 环境

```bash
sudo apt install -y gcc-aarch64-linux-gnu gzip cpio lz4 zstd
```

内核树用 Armada 的 7.3.0（`packages/kernel` 拉下来的那棵）。编译目录大概 15G，内存 8G 以上
稳一点。

## 铺补丁

```bash
python3 armada-axon30pro-port/apply.py <armada-main> armada-axon30pro-port
```

它会把面板驱动、`a31-builtin-dtb.S`、板级 DTS、内核配置片段铺进去，然后打 `kernel-patches/`
里那四个补丁。重复跑没问题，它幂等。

补丁是**在 7.2.6 + Armada 已有的 315 个补丁**上面生成的，直接对原始内核打会冲突。
要重新生成补丁用 `tools/gen-kernel-patches.py`。

## 配内核

```bash
cat ../armada-axon30pro-port/config/sm8350.config.fragment >> .config
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig
```

关键几项：内建 DTB（`CONFIG_ARM64_A31_BUILTIN_DTB=y`，绕开原厂 ABL 只喂 Android DTB 的限制）、
SoundWire、q6dsp、还有音频实验用的 stub codec。

## 编内核

顺序很重要——DTB 必须先编，Image 里用 `.incbin` 引它：

```bash
rm -f arch/arm64/kernel/a31-builtin-dtb.o
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- qcom/sm8350-zte-p875a02.dtb
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- Image.gz -j$(nproc)
```

产物就两个：`arch/arm64/boot/Image.gz` 和 `arch/arm64/boot/dts/qcom/sm8350-zte-p875a02.dtb`。

改完 DTS 一定要先删 `a31-builtin-dtb.o` 再编 `Image.gz`，这个坑我们踩过好几次——不删的话
镜像里还是旧 DTB，怎么改都没反应。

## 模块（可选）

```bash
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- modules -j$(nproc)
make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
     INSTALL_MOD_PATH=<rootfs> modules_install
```

调试的时候经常只换一个模块：把 `.ko` 直接 cp 到 `/usr/lib/modules/7.3.0+/kernel/...` 覆盖，
`depmod -a`，重启。注意 .ko 必须和运行的内核同一次构建（vermagic 对不上就加载失败）。

## initramfs

```bash
armada-axon30pro-port/initrd/build-initramfs.sh \
    <Armada 的 initramfs> dist/initramfs-a31.cpio.gz
```

拿 Armada 发布镜像里的 initramfs 当底，脚本只换里面的 `/init`；有 `repart/` 目录的话一起打进去
（开机时 init 会把 ADSP 固件、WiFi BDF、脚本复制到 rootfs）。

`/init` 干的事：建 USB gadget、等分区、repart、挂 rootfs、装固件、`switch_root`。
串口那段有个细节：只有 `UDC state = configured` 时才把输出接到 `ttyGS0`，否则留在屏幕——
这是"不插 USB 开不了机"的修复。

## 打 boot 镜像

```bash
CM="console=ttyGS0,115200 loglevel=8 ignore_loglevel msm.vram=0 \
vt.global_cursor_default=0 pcie_aspm=off pcie_port_pm=off panic=0 \
console=tty0 loglevel=7 allow_mismatched_32bit_el0 psi=1 \
cpufreq.default_governor=schedutil"

python3 armada-axon30pro-port/tools/mkbootimg_v3.py \
    Image.gz dist/initramfs-a31.cpio.gz "$CM" dist/armada-boot-a31.img
```

出来是 Android boot image v3（4096 页、不追加 DTB）。原厂 ABL 只认 v3，而且 `fastboot boot`
不工作，只能刷。

## 校验

```bash
sha256sum dist/*.img
python3 - <<'PY'
import struct
d = open('dist/armada-boot-a31.img','rb').read(64)
print(d[:8], struct.unpack('<I', d[8:12])[0])   # ANDROID! / 3
PY
```

## 踩过的坑

- 改 DTS 不删 `a31-builtin-dtb.o`：镜像不更新；
- 开 USB3（QMP PHY + super-speed）：dwc3 起不来，整机没 USB，回滚；
- GPU 两级 OPP 升序：开机挂起，回滚，保持单档 840MHz；
- `fastboot boot`：不支持，别浪费时间；
- 换内核后旧模块不重装：各种 probe 失败，先 `depmod` 再重启。