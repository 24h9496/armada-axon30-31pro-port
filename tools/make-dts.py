#!/usr/bin/env python3
"""Materialise the final Axon 30 Pro DTS for the Armada port.

Takes the bring-up DTS from the 7.3.0 tree and rewrites the board identity so
the file is self-describing for the Armada kernel package:

  * model string matches Armada's device-profile convention
  * qcom,msm-id / qcom,board-id carry the SM8350 (Lahaina) identity the stock
    ABL matches on (values read back from the device's own stock vendor_boot)

Usage: tools/make-dts.py <src.dts> <out.dts>
"""
import sys

HEADER_OLD = """// SPDX-License-Identifier: BSD-3-Clause
/*
 * Copyright (c) 2020, Linaro Limited
 */
"""

HEADER_NEW = """// SPDX-License-Identifier: BSD-3-Clause
/*
 * Copyright (c) 2020, Linaro Limited
 *
 * ZTE Axon 30 Pro (A2021 / A2022H, board P875A02) - Qualcomm SM8350 (Lahaina).
 *
 * Ported from the A31 mainline bring-up tree.  The stock ABL only boots the
 * downstream Android device tree from vendor_boot, so this board uses
 * CONFIG_ARM64_A31_BUILTIN_DTB (arch/arm64/kernel/setup.c) to boot from this
 * tree instead.  The two bootloader-identity properties below are what the
 * stock ABL reports for P875A02 (read back from its own vendor_boot/DTBO), and
 * keep the DTB selectable if it is ever shipped inside a boot image:
 *
 *     qcom,msm-id   = <415 ...>   SM8350 (Lahaina) = 0x19f
 *     qcom,board-id = <0x5 0>     board id the ABL matches for this device
 */
"""

MODEL_OLD = '\tmodel = "ZTE Axon 30 Pro (P875A02)";\n'
MODEL_NEW = '\tmodel = "ZTE Axon 30 Pro";\n'

COMPAT_OLD = '\tcompatible = "zte,p875a02", "qcom,sm8350";\n'
COMPAT_NEW = ('\tcompatible = "zte,p875a02", "qcom,sm8350";\n'
              '\tqcom,msm-id = <0x19f 0x10000>, <0x19f 0x10001>, <0x19f 0x20000>,\n'
              '\t\t      <0x19f 0x20001>;\n'
              '\tqcom,board-id = <0x5 0>;\n')

# Linux 7.2.6 has no SM8350 video codec node at all (iris landed in 7.3.0), so
# the reference has to go; keep a note so the gap is not mistaken for a typo.
IRIS_OLD = """/*
 * Venus 视频编解码器（H.264 / HEVC / VP9 硬解）。
 * 需要固件 qcom/venus-5.2/venus.mbn（已放入 /lib/firmware）。
 */
&iris {
\tstatus = "okay";
};
"""

IRIS_NEW = """/*
 * 视频硬解（Venus / iris，H.264 / HEVC / VP9）。
 * 7.3.0 的 sm8350.dtsi 才有 iris 节点（"qcom,sm8350-iris"），Armada 用的
 * 7.2.6 主线上还没有，因此这里不引用。要硬解需等内核升到 7.3，或把 7.3 的
 * iris 支持回移到 7.2.6。
 */
"""


# The stock modem_a firmware partition delivers the split ".mdt + .bNN"
# form, not the single-file ".mbn" the downstream tree names.  Keep the
# booting ADSP as-is and point the other two at what actually exists.
CDSP_OLD = ('&cdsp {\n'
            '\tstatus = "okay";\n'
            '\tfirmware-name = "qcom/sm8350/cdsp.mbn";\n'
            '};\n')
CDSP_NEW = ('&cdsp {\n'
            '\tstatus = "okay";\n'
            '\t/* stock ships the split form: cdsp.mdt + cdsp.b00..b15 */\n'
            '\tfirmware-name = "qcom/sm8350/cdsp.mdt";\n'
            '};\n')

SLPI_OLD = ('&slpi {\n'
            '\tstatus = "okay";\n'
            '\tfirmware-name = "qcom/sm8350/slpi.mbn";\n'
            '};\n')
SLPI_NEW = ('&slpi {\n'
            '\tstatus = "okay";\n'
            '\t/* sensors (SSC) live on SLPI; Armada\'s libssc needs it.\n'
            '\t * stock ships slpi.mdt + slpi.b00..b23 */\n'
            '\tfirmware-name = "qcom/sm8350/slpi.mdt";\n'
            '};\n')

MPSS_OLD = ('&mpss {\n'
            '\tstatus = "okay";\n'
            '\tfirmware-name = "qcom/sm8350/modem.mbn";\n'
            '};\n')
MPSS_NEW = ('&mpss {\n'
            '\t/*\n'
            '\t * Off: this is a handheld gaming device with no telephony use\n'
            '\t * case, and the modem set is 83 MB (modem.mdt + modem.b00..b27).\n'
            '\t * The stock modem_a partition has all of it; to enable, set\n'
            '\t * status = "okay" and firmware-name = "qcom/sm8350/modem.mdt",\n'
            '\t * and copy those 29 files into\n'
            '\t * system_files/usr/lib/firmware/qcom/sm8350/.\n'
            '\t */\n'
            '\tstatus = "disabled";\n'
            '};\n')


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    text = open(src, encoding="utf-8").read()

    for old, new, what in (
        (HEADER_OLD, HEADER_NEW, "header"),
        (MODEL_OLD, MODEL_NEW, "model"),
        (COMPAT_OLD, COMPAT_NEW, "compatible"),
        (IRIS_OLD, IRIS_NEW, "iris block"),
        (CDSP_OLD, CDSP_NEW, "cdsp firmware"),
        (SLPI_OLD, SLPI_NEW, "slpi firmware"),
        (MPSS_OLD, MPSS_NEW, "mpss block"),
    ):
        n = text.count(old)
        if n != 1:
            raise SystemExit(f"{what}: anchor found {n} times, expected 1")
        text = text.replace(old, new)

    open(dst, "w", encoding="utf-8").write(text)
    print(f"wrote {dst} ({len(text)} bytes)")


if __name__ == "__main__":
    main()