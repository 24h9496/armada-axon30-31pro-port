/* SPDX-License-Identifier: GPL-2.0-only */
/* Built-in mainline DTB for the ZTE Axon 31 Pro (see setup.c) */
	.section .rodata, "a"
	.balign 8
	.global __a31_dtb_start
__a31_dtb_start:
	.incbin CONFIG_ARM64_A31_BUILTIN_DTB_PATH
	.global __a31_dtb_end
__a31_dtb_end:
