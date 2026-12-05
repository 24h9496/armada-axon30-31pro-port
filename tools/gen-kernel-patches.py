#!/usr/bin/env python3
"""Generate the two kernel patches for the ZTE Axon 30 Pro (A2022H) Armada port.

  tools/gen-kernel-patches.py <port-dir> <kernel-src-dir> <out-dir>

<port-dir>      armada-axon30pro-port (holds kernel-src/ with new files)
<kernel-src-dir> pristine Linux 7.2.6 tree (context source + verification)
<out-dir>       target dir for the generated .patch files

The generated patches use `a/`...`b/` prefixes so Armada's build-kernel.sh
(`patch -p1` inside the kernel source) applies them unchanged.
"""
import difflib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def read(p):
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


def new_file_patch(path, content, mode=0o100644):
    lines = content.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    # No `index` line: an all-zero blob id on the right side makes GNU patch
    # read the hunk as a deletion instead of a creation.
    out = [
        f"diff --git a/{path} b/{path}\n",
        f"new file mode {mode:o}\n",
        "--- /dev/null\n",
        f"+++ b/{path}\n",
        f"@@ -0,0 +1,{len(lines)} @@\n",
    ]
    out += ["+" + ln for ln in lines]
    return "".join(out)


def modified_file_patch(path, old, new):
    if old == new:
        raise SystemExit(f"{path}: edit produced no change")
    diff = list(difflib.unified_diff(
        old.splitlines(keepends=True),
        new.splitlines(keepends=True),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
        n=3,
    ))
    if not diff:
        raise SystemExit(f"{path}: empty diff")
    return f"diff --git a/{path} b/{path}\n" + "".join(diff)


def replace_once(text, old, new, what):
    n = text.count(old)
    if n != 1:
        raise SystemExit(f"{what}: anchor found {n} times, expected 1\n---\n{old}\n---")
    return text.replace(old, new)


# --------------------------------------------------------------------------
# 1. Panel driver: new files + Kconfig + Makefile
# --------------------------------------------------------------------------
PANEL_FILES = [
    "drivers/gpu/drm/panel/panel-zte-rm692e1.c",
    "drivers/gpu/drm/panel/panel-zte-rm692e1-cmds.h",
    "drivers/gpu/drm/panel/panel-zte-rm692e1-seq.h",
]

PANEL_KCONFIG_BLOCK = """config DRM_PANEL_ZTE_RM692E1
\ttristate "ZTE RM692E1 AMOLED panel"
\tdepends on DRM && OF
\tdepends on BACKLIGHT_CLASS_DEVICE
\tselect DRM_MIPI_DSI
\tselect VIDEOMODE_HELPERS
\tselect DRM_DISPLAY_DSC_HELPER
\thelp
\t  Say Y here if you want to enable support for the Visionox RM692E1
\t  AMOLED panel (1080x2400, DSI command mode, DSC) used in the ZTE
\t  Axon 30 Pro (P875A02).

"""


def gen_panel_patch(port, ksrc):
    parts = []
    for rel in PANEL_FILES:
        src = os.path.join(port, "kernel-src", rel)
        if not os.path.exists(src):
            raise SystemExit(f"missing source file: {src}")
        parts.append(new_file_patch(rel, read(src)))

    # Kconfig: append before the closing endmenu of the panel menu.
    kc_rel = "drivers/gpu/drm/panel/Kconfig"
    kc_old = read(os.path.join(ksrc, kc_rel))
    anchor = "endmenu\n"
    if not kc_old.endswith(anchor):
        raise SystemExit("panel Kconfig does not end with 'endmenu'")
    kc_new = kc_old[: -len(anchor)] + PANEL_KCONFIG_BLOCK + anchor
    parts.append(modified_file_patch(kc_rel, kc_old, kc_new))

    # Makefile: add the object next to the other Visionox/ZTE panels.
    mk_rel = "drivers/gpu/drm/panel/Makefile"
    mk_old = read(os.path.join(ksrc, mk_rel))
    mk_anchor = ("obj-$(CONFIG_DRM_PANEL_VISIONOX_R66451) "
                 "+= panel-visionox-r66451.o\n")
    mk_new = replace_once(
        mk_old, mk_anchor,
        mk_anchor + "obj-$(CONFIG_DRM_PANEL_ZTE_RM692E1) += panel-zte-rm692e1.o\n",
        "panel Makefile",
    )
    parts.append(modified_file_patch(mk_rel, mk_old, mk_new))

    header = """From: a31 port <port@a31.local>
Subject: [PATCH] drm/panel: add the ZTE RM692E1 AMOLED panel (Axon 30 Pro)

The Axon 30 Pro (P875A02) drives a Visionox RM692E1 panel over 4-lane DSI in
command mode with DSC.  The initialisation sequence is taken from the vendor
device tree; the driver was written for the mainline mipi-dsi panel API and
needs nothing downstream.

Signed-off-by: a31 port <port@a31.local>
---
"""
    return header + "".join(parts)


# --------------------------------------------------------------------------
# 2. Built-in DTB takeover (stock ABL hands us an Android DT)
# --------------------------------------------------------------------------
S_VALUE = """/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Mainline device tree compiled into the kernel image.
 *
 * The stock Qualcomm ABL on several phones can only boot the downstream
 * Android device tree it carries in vendor_boot, plus its own DTBO overlays.
 * Mainline cannot consume that tree, so the bootloader is left with it and
 * arch/arm64/kernel/setup.c swaps in this one, keeping only the properties the
 * bootloader owns (/chosen and /memory).
 */
\t.section .rodata, "a"
\t.balign 8
\t.global __a31_dtb_start
__a31_dtb_start:
\t.incbin CONFIG_ARM64_A31_BUILTIN_DTB_PATH
\t.global __a31_dtb_end
__a31_dtb_end:
"""

KCONFIG_BLOCK = """config ARM64_A31_BUILTIN_DTB
\tbool "Boot with a mainline device tree compiled into the kernel"
\thelp
\t  Some Qualcomm phones can only boot the downstream Android device tree
\t  their bootloader ships, and its DTBO overlays describe bindings mainline
\t  does not implement.  With this enabled the kernel keeps the bootloader's
\t  tree, takes over only /chosen and /memory from it, and then boots from the
\t  mainline tree at ARM64_A31_BUILTIN_DTB_PATH.

\t  The takeover is limited to the boards listed in setup.c, so one kernel
\t  built this way still boots every other board from its own device tree.

config ARM64_A31_BUILTIN_DTB_PATH
\tstring "Path to the built-in DTB"
\tdefault "arch/arm64/boot/dts/qcom/sm8350-zte-axon30pro.dtb"
\tdepends on ARM64_A31_BUILTIN_DTB

"""

SETUP_BLOCK = """#ifdef CONFIG_ARM64_A31_BUILTIN_DTB
/*
 * Boot from a mainline device tree compiled into the kernel.
 *
 * The stock ABL of some Qualcomm phones only boots the downstream Android DT
 * from vendor_boot with its own DTBO overlays applied.  That tree describes
 * vendor bindings (downstream mdss, panel clocks, regulators) which mainline
 * does not implement, so the board comes up with no working display.  Refusing
 * the bootloader's tree is not an option: it also owns the initrd pointer and
 * the memory map.
 *
 * Instead the bootloader keeps its tree and the kernel swaps in the built-in
 * mainline tree, carrying over /chosen (bootargs, initrd, KASLR/rng seeds) and
 * the /memory banks.  Every other board keeps the tree it was booted with,
 * because the swap is gated on a downstream-compatible root node below.
 */
static const char * const a31_boot_dt_compat[] = {
	"qcom,lahaina",
};

static bool a31_have_builtin;

extern const u8 __a31_dtb_start[];
static u8 a31_fdt[SZ_1M] __aligned(SZ_4K);

static const char * const a31_chosen_props[] = {
	"bootargs", "linux,initrd-start", "linux,initrd-end", "kaslr-seed", "rng-seed",
};

/*
 * True when the bootloader's root node is a downstream tree we have to replace.
 * A root node that already advertises a mainline board compatible is left
 * untouched, so an image that also ships the DTB in the boot image keeps
 * working.
 */
static bool __init a31_boot_dt_is_downstream(const void *boot)
{
	const char *compat;
	int len, i;
	size_t j;

	if (fdt_path_offset(boot, "/") < 0)
		return false;

	compat = fdt_getprop(boot, 0, "compatible", &len);
	if (!compat || len <= 0)
		return false;

	for (i = 0; i < len; i += strlen(compat + i) + 1) {
		for (j = 0; j < ARRAY_SIZE(a31_boot_dt_compat); j++)
			if (!strcmp(compat + i, a31_boot_dt_compat[j]))
				return true;
	}

	return false;
}

static void * __init a31_builtin_fdt(const void *boot)
{
	int bc, oc, bm, om, len, i;
	const void *p;

	if (fdt_open_into(__a31_dtb_start, a31_fdt, sizeof(a31_fdt)))
		return NULL;

	bc = fdt_path_offset(boot, "/chosen");
	oc = fdt_path_offset(a31_fdt, "/chosen");
	if (oc < 0)
		oc = fdt_add_subnode(a31_fdt, 0, "chosen");
	if (bc >= 0 && oc >= 0) {
		for (i = 0; i < ARRAY_SIZE(a31_chosen_props); i++) {
			p = fdt_getprop(boot, bc, a31_chosen_props[i], &len);
			if (p)
				fdt_setprop(a31_fdt, oc, a31_chosen_props[i], p, len);
		}
	}

	bm = fdt_path_offset(boot, "/memory");
	om = fdt_path_offset(a31_fdt, "/memory");
	if (bm >= 0 && om >= 0) {
		p = fdt_getprop(boot, bm, "reg", &len);
		if (p)
			fdt_setprop(a31_fdt, om, "reg", p, len);
	}

	return a31_fdt;
}

/*
 * The Gunyah/Haven hypervisor watchdog resets these phones about ten seconds
 * after handoff unless it is pinged.  Only relevant on the boards above, so it
 * is issued once, and only when the built-in tree was actually taken over.
 */
static int __init a31_gunyah_wdt_disable(void)
{
	struct arm_smccc_res res;

	if (!a31_have_builtin)
		return 0;

	arm_smccc_1_1_smc(ARM_SMCCC_CALL_VAL(ARM_SMCCC_FAST_CALL,
					     ARM_SMCCC_SMC_32,
					     ARM_SMCCC_OWNER_VENDOR_HYP,
					     0x0005),
			  BIT(1), 0, &res);
	pr_info("a31: gunyah wdt disable -> %ld\\n", (long)res.a0);
	return 0;
}
early_initcall(a31_gunyah_wdt_disable);
#endif

"""

SETUP_FUNC_OLD = """static void __init setup_machine_fdt(phys_addr_t dt_phys)
{
\tint size = 0;
\tvoid *dt_virt = fixmap_remap_fdt(dt_phys, &size, PAGE_KERNEL);
\tconst char *name;

\tif (dt_virt)
\t\tmemblock_reserve(dt_phys, size);
"""

SETUP_FUNC_NEW = """static void __init setup_machine_fdt(phys_addr_t dt_phys)
{
\tint size = 0;
\tvoid *dt_virt = fixmap_remap_fdt(dt_phys, &size, PAGE_KERNEL);
\tconst char *name;

\tif (dt_virt)
\t\tmemblock_reserve(dt_phys, size);

#ifdef CONFIG_ARM64_A31_BUILTIN_DTB
\tif (dt_virt && a31_boot_dt_is_downstream(dt_virt)) {
\t\tvoid *b = a31_builtin_fdt(dt_virt);

\t\tif (b) {
\t\t\tdt_virt = b;
\t\t\tdt_phys = __pa_symbol(b);
\t\t\ta31_have_builtin = true;
\t\t}
\t}
#endif
"""

SETUP_RO_OLD = """\t/* Early fixups are done, map the FDT as read-only now */
\tfixmap_remap_fdt(dt_phys, &size, PAGE_KERNEL_RO);
"""

SETUP_RO_NEW = """\t/* Early fixups are done, map the FDT as read-only now */
#ifdef CONFIG_ARM64_A31_BUILTIN_DTB
\tif (!a31_have_builtin)
#endif
\t\tfixmap_remap_fdt(dt_phys, &size, PAGE_KERNEL_RO);
"""

INCLUDE_OLD = "#include <linux/arm-smccc.h>\n"
INCLUDE_ANCHOR = "#include <linux/acpi.h>\n"
# libfdt.h is not pulled in by of_fdt.h, and the built-in-DTB code uses the raw
# fdt_* API (fdt_open_into/fdt_path_offset/fdt_getprop/...).
LIBFDT_OLD = "#include <linux/libfdt.h>\n"
LIBFDT_ANCHOR = "#include <linux/of_fdt.h>\n"


def gen_builtin_dtb_patch(port, ksrc):
    parts = [new_file_patch("arch/arm64/kernel/a31-builtin-dtb.S", S_VALUE)]

    # arch/arm64/Kconfig
    kc_rel = "arch/arm64/Kconfig"
    kc_old = read(os.path.join(ksrc, kc_rel))
    kc_new = replace_once(
        kc_old, 'endmenu # "Boot options"\n',
        KCONFIG_BLOCK + 'endmenu # "Boot options"\n', "arm64 Kconfig")
    parts.append(modified_file_patch(kc_rel, kc_old, kc_new))

    # arch/arm64/kernel/Makefile
    mk_rel = "arch/arm64/kernel/Makefile"
    mk_old = read(os.path.join(ksrc, mk_rel))
    mk_new = replace_once(
        mk_old, "subdir- += vdso vdso32\n",
        "subdir- += vdso vdso32\n"
        "\n"
        "obj-$(CONFIG_ARM64_A31_BUILTIN_DTB)\t+= a31-builtin-dtb.o\n",
        "arm64 kernel Makefile")
    parts.append(modified_file_patch(mk_rel, mk_old, mk_new))

    # arch/arm64/kernel/setup.c
    sc_rel = "arch/arm64/kernel/setup.c"
    sc_old = read(os.path.join(ksrc, sc_rel))
    sc_new = replace_once(sc_old, INCLUDE_ANCHOR,
                          INCLUDE_ANCHOR + INCLUDE_OLD, "setup.c includes")
    sc_new = replace_once(sc_new, LIBFDT_ANCHOR,
                          LIBFDT_ANCHOR + LIBFDT_OLD, "setup.c libfdt include")
    sc_new = replace_once(sc_new, SETUP_FUNC_OLD,
                          SETUP_BLOCK + SETUP_FUNC_NEW, "setup.c function head")
    sc_new = replace_once(sc_new, SETUP_RO_OLD, SETUP_RO_NEW,
                          "setup.c read-only remap")
    parts.append(modified_file_patch(sc_rel, sc_old, sc_new))

    header = """From: a31 port <port@a31.local>
Subject: [PATCH] arm64: boot from a mainline DT compiled into the kernel

The stock Qualcomm ABL on the ZTE Axon 30 Pro (SM8350/Lahaina) only boots the
downstream Android device tree from vendor_boot with its DTBO overlays applied.
That tree uses vendor bindings mainline does not implement, so the panel, the
display clock controller and the regulators never probe and the device has no
display.

Keep the bootloader's tree, then swap in a mainline tree compiled into the
image and carry over /chosen and /memory.  The swap is gated on the bootloader's
root compatible, so a kernel built with this option still boots every other
board from its own device tree, and the Gunyah watchdog poke is only issued on
the boards that take the swap.

Signed-off-by: a31 port <port@a31.local>
---
"""
    return header + "".join(parts)


# --------------------------------------------------------------------------
# 3. DRM: more than one DSC slice per packet (backport from 7.3.0)
# --------------------------------------------------------------------------
DSI_HDR_ANCHOR = ("/* transmit data ending at the same time for all lanes within one hsync */\n"
                  "#define MIPI_DSI_HS_PKT_END_ALIGNED\tBIT(12)\n")
DSI_HDR_NEW = ("/* pack all DSC slices for a line into a single packet */\n"
               "#define MIPI_DSI_MODE_DSC_ALL_SLICES_IN_PKT\tBIT(13)\n")

HOST_STRUCT_OLD = ("\tstruct drm_display_mode *mode;\n"
                   "\tstruct drm_dsc_config *dsc;\n")
HOST_STRUCT_NEW = ("\tstruct drm_display_mode *mode;\n"
                   "\tstruct drm_dsc_config *dsc;\n"
                   "\tunsigned int dsc_slice_per_pkt;\n")

HOST_BYTES_OLD = ("\tbytes_per_pkt = dsc->slice_chunk_size; /* * slice_per_pkt; */\n"
                  "\n"
                  "\teol_byte_num = total_bytes_per_intf % 3;\n"
                  "\n"
                  "\t/*\n"
                  "\t * Typically, pkt_per_line = slice_per_intf * slice_per_pkt.\n"
                  "\t *\n"
                  "\t * Since the current driver only supports slice_per_pkt = 1,\n"
                  "\t * pkt_per_line will be equal to slice per intf for now.\n"
                  "\t */\n"
                  "\tpkt_per_line = slice_per_intf;\n")
HOST_BYTES_NEW = ("\tbytes_per_pkt = dsc->slice_chunk_size * msm_host->dsc_slice_per_pkt;\n"
                  "\n"
                  "\teol_byte_num = total_bytes_per_intf % 3;\n"
                  "\tpkt_per_line = slice_per_intf / msm_host->dsc_slice_per_pkt;\n")

HOST_WC_OLD = ("\t\telse\n"
               "\t\t\t/*\n"
               "\t\t\t * When DSC is enabled, WC = slice_chunk_size * slice_per_pkt + 1.\n"
               "\t\t\t * Currently, the driver only supports default value of slice_per_pkt = 1\n"
               "\t\t\t *\n"
               "\t\t\t * TODO: Expand mipi_dsi_device struct to hold slice_per_pkt info\n"
               "\t\t\t *       and adjust DSC math to account for slice_per_pkt.\n"
               "\t\t\t */\n"
               "\t\t\twc = msm_host->dsc->slice_chunk_size + 1;\n")
HOST_WC_NEW = ("\t\telse\n"
               "\t\t\t/*\n"
               "\t\t\t * When DSC is enabled, WC = slice_chunk_size * slice_per_pkt + 1.\n"
               "\t\t\t */\n"
               "\t\t\twc = msm_host->dsc->slice_chunk_size * msm_host->dsc_slice_per_pkt + 1;\n")

HOST_ATTACH_OLD = ("\tmsm_host->mode_flags = dsi->mode_flags;\n"
                   "\tif (dsi->dsc)\n"
                   "\t\tmsm_host->dsc = dsi->dsc;\n")
HOST_ATTACH_NEW = ("\tmsm_host->mode_flags = dsi->mode_flags;\n"
                   "\tif (dsi->dsc) {\n"
                   "\t\tmsm_host->dsc = dsi->dsc;\n"
                   "\t\tif (dsi->mode_flags & MIPI_DSI_MODE_DSC_ALL_SLICES_IN_PKT)\n"
                   "\t\t\tmsm_host->dsc_slice_per_pkt = dsi->dsc->slice_count;\n"
                   "\t\telse\n"
                   "\t\t\tmsm_host->dsc_slice_per_pkt = 1;\n"
                   "\t}\n")


def gen_slice_per_pkt_patch(port, ksrc):
    parts = []

    hdr_rel = "include/drm/drm_mipi_dsi.h"
    hdr_old = read(os.path.join(ksrc, hdr_rel))
    hdr_new = replace_once(hdr_old, DSI_HDR_ANCHOR,
                           DSI_HDR_ANCHOR + DSI_HDR_NEW, "drm_mipi_dsi.h flag")
    parts.append(modified_file_patch(hdr_rel, hdr_old, hdr_new))

    host_rel = "drivers/gpu/drm/msm/dsi/dsi_host.c"
    host_old = read(os.path.join(ksrc, host_rel))
    host_new = replace_once(host_old, HOST_STRUCT_OLD, HOST_STRUCT_NEW,
                            "dsi_host struct")
    host_new = replace_once(host_new, HOST_BYTES_OLD, HOST_BYTES_NEW,
                            "dsi_host packet math")
    host_new = replace_once(host_new, HOST_WC_OLD, HOST_WC_NEW,
                            "dsi_host word count")
    host_new = replace_once(host_new, HOST_ATTACH_OLD, HOST_ATTACH_NEW,
                            "dsi_host attach")
    parts.append(modified_file_patch(host_rel, host_old, host_new))

    header = """From: a31 port <port@a31.local>
Subject: [PATCH] drm/msm/dsi: allow packing more than one DSC slice per packet

Linux 7.2.6 hardcodes slice_per_pkt = 1 in the DSI host, so a DSC panel that
splits a line into several slices gets one packet per slice with the word count
of a single slice.  Panels that expect all slices of a line in one packet (the
Visionox RM692E1 in the ZTE Axon 30 Pro, 2 slices of 540 pixels) then receive
badly framed compressed data.

Backport the upstream mechanism: carry dsc_slice_per_pkt on the host, let a DSI
device request slice_count slices per packet with
MIPI_DSI_MODE_DSC_ALL_SLICES_IN_PKT, and use it in the packet-per-line and word
count math.  Devices that do not set the flag keep the old behaviour.

Signed-off-by: a31 port <port@a31.local>
---
"""
    return header + "".join(parts)


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    port, ksrc, outdir = sys.argv[1:4]
    os.makedirs(outdir, exist_ok=True)

    for name, fn in (
        ("2100-drm-panel-add-zte-rm692e1.patch", gen_panel_patch),
        ("2101-arm64-builtin-dtb-for-downstream-abl.patch", gen_builtin_dtb_patch),
        ("2102-drm-msm-dsi-slice-per-pkt.patch", gen_slice_per_pkt_patch),
    ):
        text = fn(port, ksrc)
        path = os.path.join(outdir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {path} ({len(text)} bytes, {text.count(chr(10))} lines)")


if __name__ == "__main__":
    main()