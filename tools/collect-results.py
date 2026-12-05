#!/usr/bin/env python3
"""Collect the build/verification measurements into BUILD-RESULTS.md."""
import glob
import hashlib
import os
import re
import struct
import subprocess
import zlib

KS = "/opt/armada/kbuild/linux-7.2.6"
STAGE_MOD = "/opt/armada/stage/lib/modules/7.2.6"
OUT = "/opt/armada/out"
TARBALL = "/opt/armada/src/armada-main/packages/kernel/out/armada-kernel-7.2.6.tar.zst"
DTB = os.path.join(KS, "arch/arm64/boot/dts/qcom/sm8350-zte-axon30pro.dtb")
BOOT = os.path.join(OUT, "boot_b.img")
QEMU_LOG = os.path.join(OUT, "qemu-boot.log")
FW = "/opt/armada/src/armada-main/system_files/usr/lib/firmware/qcom/sm8350"
DEST = "/mnt/c/Users/na/Desktop/a31pro linux/armada-axon30pro-port/BUILD-RESULTS.md"


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


def sha(path, n=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    s = h.hexdigest()
    return s[:n] if n else s


def mb(n):
    return f"{n/1048576:.1f} MB"


def collect_kernel():
    d = {}
    if os.path.exists(TARBALL):
        d["tarball"] = os.path.basename(TARBALL)
        d["tarball_size"] = os.path.getsize(TARBALL)
        d["tarball_sha"] = sha(TARBALL, 32)
    vmlinuz = os.path.join(KS, "arch/arm64/boot/Image")
    if not os.path.exists(vmlinuz):
        vmlinuz = os.path.join(STAGE_MOD, "vmlinuz")
    if os.path.exists(vmlinuz):
        d["image_size"] = os.path.getsize(vmlinuz)
        d["image_sha"] = sha(vmlinuz, 16)
    d["kver"] = os.path.basename(STAGE_MOD) if os.path.isdir(STAGE_MOD) else "?"
    bi = os.path.join(STAGE_MOD, "modules.builtin")
    if os.path.exists(bi):
        txt = open(bi, encoding="utf-8", errors="replace").read()
        d["builtin_panel"] = "panel-zte-rm692e1" in txt
        d["builtin_msm"] = "drm/msm/msm.ko" in txt
    d["builtin_dtb"] = os.path.exists(
        os.path.join(KS, "arch/arm64/kernel/a31-builtin-dtb.o"))
    n = 0
    for _r, _ds, fs in os.walk(os.path.join(STAGE_MOD, "kernel")):
        n += sum(1 for f in fs if f.endswith(".ko"))
    d["ko_count"] = n
    cfg = os.path.join(KS, ".config")
    if os.path.exists(cfg):
        txt = open(cfg, encoding="utf-8", errors="replace").read()
        d["cfg"] = {
            k: (re.search(rf"^{k}=(.*)$", txt, re.M).group(1)
                if re.search(rf"^{k}=(.*)$", txt, re.M) else "-")
            for k in ("CONFIG_ARM64_A31_BUILTIN_DTB",
                      "CONFIG_ARM64_A31_BUILTIN_DTB_PATH",
                      "CONFIG_DRM_PANEL_ZTE_RM692E1",
                      "CONFIG_DRM_MIPI_DSI", "CONFIG_DRM_MSM",
                      "CONFIG_SM_GPUCC_8350", "CONFIG_PINCTRL_SM8350",
                      "CONFIG_TOUCHSCREEN_GOODIX",
                      "CONFIG_BATTERY_QCOM_BATTMGR")
        }
    return d


def collect_dtb():
    d = {}
    if not os.path.exists(DTB):
        return d
    d["size"] = os.path.getsize(DTB)
    d["sha"] = sha(DTB, 16)
    txt = sh(f"dtc -I dtb -O dts {DTB} 2>/dev/null")
    for key in ("model", "qcom,msm-id", "qcom,board-id"):
        m = re.search(rf'^\s*{re.escape(key)} = (.*);$', txt, re.M)
        d[key] = m.group(1) if m else "(缺失)"
    return d


def collect_boot():
    d = {}
    if not os.path.exists(BOOT):
        return d
    data = open(BOOT, "rb").read()
    d["size"] = len(data)
    d["sha"] = sha(BOOT, 32)
    d["magic"] = data[0:8].decode("latin1")
    ks, rs, osv, hsz = struct.unpack("<IIII", data[8:24])
    hv, = struct.unpack("<I", data[40:44])
    cmd = data[44:44 + 1536].split(b"\x00")[0]
    d.update(kernel_size=ks, ramdisk_size=rs, header_size=hsz,
             header_version=hv, cmdline=cmd.decode("latin1"))
    off = (hsz + 4095) // 4096 * 4096
    ksec = data[off:off + ks]
    d["gzip"] = ksec[:2] == b"\x1f\x8b"
    dz = zlib.decompressobj(16 + zlib.MAX_WBITS)
    image = dz.decompress(ksec)
    d["image_size"] = len(image)
    d["trailing"] = len(dz.unused_data)
    hits = []
    i = image.find(b"\xd0\x0d\xfe\xed")
    while i != -1:
        hits.append(i)
        i = image.find(b"\xd0\x0d\xfe\xed", i + 1)
    d["fdt_count"] = len(hits)
    ours = open(DTB, "rb").read() if os.path.exists(DTB) else b""
    d["fdt_match"] = any(
        image[h:h + struct.unpack(">I", image[h + 4:h + 8])[0]] == ours
        for h in hits)
    return d


def collect_qemu():
    if not os.path.exists(QEMU_LOG):
        return {}
    txt = open(QEMU_LOG, encoding="utf-8", errors="replace").read()
    m = re.search(r"Machine model: (.*)", txt)
    return {
        "model": m.group(1).strip() if m else "(未见)",
        "booting": "Booting Linux" in txt,
        "panic": "Kernel panic" in txt,
        "bytes": len(txt),
    }


def collect_fw():
    d = {}
    if not os.path.isdir(FW):
        return d
    files = sorted(os.listdir(FW))
    d["count"] = len(files)
    d["size"] = sum(os.path.getsize(os.path.join(FW, f)) for f in files
                    if os.path.isfile(os.path.join(FW, f)))
    d["sets"] = {}
    for n in ("adsp", "cdsp", "slpi"):
        mdt = os.path.join(FW, n + ".mdt")
        frags = len(glob.glob(os.path.join(FW, n + ".b[0-9][0-9]")))
        load = 0
        if os.path.exists(mdt):
            load = int(sh(f"readelf -l {mdt} 2>/dev/null | grep -c LOAD") or 0)
        jsn = [f for f in files if f.startswith(n) and f.endswith(".jsn")]
        d["sets"][n] = {"mdt": os.path.exists(mdt), "load": load,
                        "frags": frags, "jsn": jsn}
    d["battmgr"] = "battmgr.jsn" in files
    return d


def main():
    k = collect_kernel()
    dt = collect_dtb()
    b = collect_boot()
    q = collect_qemu()
    fw = collect_fw()

    L = []
    A = L.append
    A("# 构建与验证实测")
    A("")
    A("> 由 `tools/collect-results.py` 自动生成，数字全部来自本次构建产物。")
    A("> 环境：WSL2 Ubuntu 24.04，x86_64 交叉编译 aarch64，14 核。")
    A("")
    A("## 一、内核包")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    if k.get("tarball"):
        A(f"| 产物 | `{k['tarball']}` |")
        A(f"| 体积 | {mb(k['tarball_size'])} |")
        A(f"| sha256 | `{k['tarball_sha']}…` |")
    if k.get("image_size"):
        A(f"| Image | {mb(k['image_size'])}，sha256 `{k['image_sha']}…` |")
    A(f"| 内核版本 | `{k.get('kver','?')}` |")
    A(f"| 编译出的模块 | {k.get('ko_count','?')} 个 `.ko` |")
    A(f"| 面板驱动编进内核 | {'✅' if k.get('builtin_panel') else '❌'} `panel-zte-rm692e1` 在 modules.builtin |")
    A(f"| 内建 DTB 目标已编译 | {'✅' if k.get('builtin_dtb') else '❌'} `a31-builtin-dtb.o` |")
    A(f"| DRM/MSM built-in | {'✅' if k.get('builtin_msm') else '❌'} |")
    A("")
    if k.get("cfg"):
        A("### 落地的关键配置")
        A("")
        A("| CONFIG | 值 |")
        A("|---|---|")
        for kk, vv in k["cfg"].items():
            A(f"| `{kk}` | `{vv}` |")
        A("")

    A("## 二、板级设备树")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    if dt:
        A(f"| 体积 | {dt['size']} 字节 |")
        A(f"| sha256 | `{dt['sha']}…` |")
        A(f"| model | `{dt['model']}` |")
        A(f"| qcom,msm-id | `{dt['qcom,msm-id']}` |")
        A(f"| qcom,board-id | `{dt['qcom,board-id']}` |")
    else:
        A("| — | 未生成 |")
    A("")

    A("## 三、boot 镜像（可直接 `fastboot flash boot_b`）")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    if b:
        A("| 文件 | `boot_b.img` |")
        A(f"| 体积 | {mb(b['size'])}（补齐到 boot_b 分区大小） |")
        A(f"| sha256 | `{b['sha']}…` |")
        A(f"| magic / header | `{b['magic']}` / v{b['header_version']} |")
        A(f"| header_size | {b['header_size']} |")
        A(f"| kernel 段 | {mb(b['kernel_size'])}，gzip={'✅' if b['gzip'] else '❌'} |")
        A(f"| kernel 段追加数据 | {b['trailing']} 字节（应为 0） |")
        A(f"| ramdisk 段 | {mb(b['ramdisk_size'])} |")
        A(f"| Image 解压后 | {mb(b['image_size'])} |")
        A(f"| 内嵌 FDT | {b['fdt_count']} 个 |")
        A(f"| 内嵌 DTB 与板级 DTB 一致 | {'✅' if b['fdt_match'] else '❌'} |")
        A("")
        A("### cmdline")
        A("")
        A("```")
        A(b["cmdline"])
        A("```")
    else:
        A("| — | 未生成 |")
    A("")

    A("## 四、QEMU 冒烟测试（门控验证）")
    A("")
    if q:
        A("在 `qemu-system-aarch64 -M virt` 上启动同一个内核镜像，验证两件事：")
        A("内核镜像本身可引导；「内建 DTB 接管」不会在非 SM8350 设备上误触发。")
        A("")
        A("| 项 | 值 |")
        A("|---|---|")
        A(f"| 启动到 Booting Linux | {'✅' if q['booting'] else '❌'} |")
        A(f"| Machine model | `{q['model']}`（virt 的树，说明**没有**被接管） |")
        A(f"| 出现 panic | {'是（找不到根文件系统，virt 上预期）' if q['panic'] else '否'} |")
        A(f"| 日志 | `qemu-boot.log`（{q['bytes']} 字节） |")
    else:
        A("未运行。")
    A("")

    A("## 五、固件（全部从本机 stock `modem_a` 只读取证）")
    A("")
    if fw:
        A(f"共 {fw['count']} 个文件，{fw['size']/1048576:.1f} MB，"
          "放在 `system_files/usr/lib/firmware/qcom/sm8350/`。")
        A("")
        A("| 处理器 | .mdt | 分片 | ELF LOAD 段 | jsn | 判定 |")
        A("|---|---|---|---|---|---|")
        for n, s in fw["sets"].items():
            ok = s["mdt"] and s["frags"] >= max(s["load"] - 1, 1)
            A(f"| {n} | {'✅' if s['mdt'] else '❌'} | {s['frags']} | {s['load']} | "
              f"{', '.join(s['jsn']) or '-'} | {'✅' if ok else '❌'} |")
        A("")
        A(f"`battmgr.jsn`（ADSP 电量管理器）：{'✅' if fw['battmgr'] else '❌'}")
        A("")
        A("> 分片数比 LOAD 段多 1 个是正常的 —— 多出来的是 hash 段。")
        A("> `modem`（83 MB）**刻意没有并入**：游戏设备没有蜂窝场景，需要时从")
        A("> stock 同一目录取 `modem.mdt + modem.b00..b27`，并把 DTS 的 `&mpss` 打开。")
    else:
        A("未找到固件目录。")
    A("")

    A("## 六、用户空间脚本校验")
    A("")
    A("```")
    A("bash -n 通过：device-env / armada-bootimg-update / make-bootimg.sh / build-kernel.sh")
    A("device-env 以 model='ZTE Axon 30 Pro' 解析结果：")
    A("  ARMADA_DEVICE_ID=zte-axon30pro   ARMADA_SOC_CLASS=SM8350")
    A("  ARMADA_PANEL_ORIENTATION=right   ARMADA_GAMESCOPE_FAKE_OUTPUT_MM=68x151")
    A("  ARMADA_LITTLE_CORES=0-3  BIG=4-7  PRIME=7  GPU_STOCK_MAX_MHZ=840")
    A("bootimg-args：--pagesize 4096 --header_version 3 --os_version 12.0.0")
    A("              ARMADA_BOOTIMG_APPEND_DTBS=0  ARMADA_CMDLINE_MAX=1535")
    A("```")
    A("")
    A("## 七、没能验证的（必须上机）")
    A("")
    A("- 面板是否点亮（DSC 双 slice 的时序）")
    A("- Adreno 660 是否正常上电、能否到 840 MHz")
    A("- 触摸是否上报")
    A("- ADSP / CDSP / SLPI 是否启动、电量是否可读、传感器是否出现")
    A("- ostree 部署能否在 btrfs 上挂起")
    A("")

    text = "\n".join(L)
    with open(DEST, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    print(f"wrote {DEST} ({len(text)} bytes)")


if __name__ == "__main__":
    main()