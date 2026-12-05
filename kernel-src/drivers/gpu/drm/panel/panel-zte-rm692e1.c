// SPDX-License-Identifier: GPL-2.0-only
/*
 * Panel driver for the ZTE Axon 30 Pro (P875A02) main display.
 *
 * The panel is a Visionox RM692E1, 1080x2400, DSI command mode, 4 lanes.
 * The init/exit sequences are generated from the vendor device tree by
 * tools/gen-panel-cmds.py (see panel-rm692e1-cmds.h).
 */

#include <linux/backlight.h>
#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/regulator/consumer.h>

#include <drm/drm_mipi_dsi.h>
#include <drm/drm_modes.h>
#include <drm/drm_panel.h>

#include <drm/display/drm_dsc.h>
#include <drm/display/drm_dsc_helper.h>

struct rm692e1_panel {
	struct drm_panel panel;
	struct mipi_dsi_device *dsi;
	struct regulator_bulk_data supplies[2];
	struct gpio_desc *reset_gpio;
	struct drm_dsc_config dsc;
};

static inline struct rm692e1_panel *to_rm692e1_panel(struct drm_panel *panel)
{
	return container_of(panel, struct rm692e1_panel, panel);
}

#include "panel-zte-rm692e1-cmds.h"

static void rm692e1_reset(struct rm692e1_panel *ctx)
{
	if (!ctx->reset_gpio)
		return;

	gpiod_set_value_cansleep(ctx->reset_gpio, 0);
	usleep_range(10000, 11000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	usleep_range(5000, 6000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 0);
	usleep_range(10000, 11000);
}

/*
 * 刷新率切换。序列取自原厂 dtbo (FDT #42) 里的
 * zte,mdss-dsi-60fps-to-144fps-commands；刷新率由 0xFE40 页的
 * 0xBD 寄存器选择：00=60Hz, 05=90Hz, 06=120Hz, 07=144Hz。
 */
/*
 * a31: register/value pairs plus the settle time the vendor specifies after
 * each write (zte,mdss-dsi-60fps-to-144fps-commands):
 *   fe 00 -> 0 ms, 53 20 -> 20 ms, 03 06 -> 50 ms, fe 40 -> 0,
 *   bd 07 -> 0,     fe 00 -> 0,     53 28 -> 0
 * Waiting a flat 1 ms let the next command land while the panel was still
 * switching, which shows up as vertical tearing right after a redraw.
 */
struct rm692e1_refresh_step {
	u8 reg;
	u8 val;
	u16 delay_ms;
};

static const struct rm692e1_refresh_step rm692e1_fps144_seq[] = {
	{ 0xfe, 0x00,  0 },
	{ 0x53, 0x20, 20 },
	{ 0x03, 0x06, 50 },
	{ 0xfe, 0x40,  0 },
	{ 0xbd, 0x07,  0 },
	{ 0xfe, 0x00,  0 },
	{ 0x53, 0x28,  0 },
};


static int rm692e1_set_refresh(struct rm692e1_panel *ctx, unsigned int hz)
{
	struct mipi_dsi_device *dsi = ctx->dsi;
	size_t i;
	int ret;

	if (hz != 144)
		return 0;	/* 60Hz 是上电默认档 */

	for (i = 0; i < ARRAY_SIZE(rm692e1_fps144_seq); i++) {
		const struct rm692e1_refresh_step *s = &rm692e1_fps144_seq[i];
		u8 val = s->val;

		ret = mipi_dsi_dcs_write(dsi, s->reg, &val, 1);
		if (ret < 0) {
			dev_err(&dsi->dev,
				"fps switch: 0x%02x=0x%02x failed %d\n",
				s->reg, s->val, ret);
			return ret;
		}
		if (s->delay_ms)
			msleep(s->delay_ms);
	}

	dev_info(&dsi->dev, "panel refresh set to %u Hz\n", hz);
	return 0;
}

static int rm692e1_prepare(struct drm_panel *panel)
{
	struct rm692e1_panel *ctx = to_rm692e1_panel(panel);
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };

	dsi_ctx.accum_err = regulator_bulk_enable(ARRAY_SIZE(ctx->supplies),
						  ctx->supplies);
	if (dsi_ctx.accum_err)
		return dsi_ctx.accum_err;

	/*
	 * 这里只负责上电和硬复位。
	 * 初始化序列必须放在 enable() 里 —— DPMS 关屏走的是
	 * disable() -> enable()，不会经过 prepare()。
	 */
	rm692e1_reset(ctx);

	return 0;
}

static int rm692e1_disable(struct drm_panel *panel)
{
	struct rm692e1_panel *ctx = to_rm692e1_panel(panel);
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };

	rm692e1_off(&dsi_ctx);

	return dsi_ctx.accum_err;
}

static int rm692e1_unprepare(struct drm_panel *panel)
{
	struct rm692e1_panel *ctx = to_rm692e1_panel(panel);

	if (ctx->reset_gpio)
		gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	regulator_bulk_disable(ARRAY_SIZE(ctx->supplies), ctx->supplies);

	return 0;
}

/*
 * 1144 x 2432 x 60 Hz 的像素时钟约为 167 MHz，但命令模式下这个 .clock
 * 只用来推导 DSI 链路速率。原厂把 DSI 位时钟跑在 850~900 MHz
 * （qcom,mdss-dsi-panel-clockrate），而我们按 167 MHz 推导出来的位时钟
 * 只有 308 MHz，内容复杂时链路不够用，表现为黑条纹花屏。
 *
 * 按主线公式反推：bit = mode_clock/3 * 3/lanes * 8
 *   想要 bit = 850 MHz  =>  mode_clock ≈ 425 MHz
 */
static const struct drm_display_mode rm692e1_mode = {
	/*
	 * 416.4 MHz：命令模式下这个 clock 只用来推导 DSI 链路速率；
	 * 按 DSC 压缩比换算后位时钟正好 925.8 MHz，与原厂
	 * qcom,mdss-dsi-panel-clockrate（144fps = 0x372e9640）一致。
	 * 之前用 400638 得到的位时钟偏低，DSI PLL 锁不上 -> 花屏。
	 * （之前 501000 会算出 180Hz，超过面板支持的 144Hz 上限，导致掉帧/花屏）
	 * 像素时钟（167 MHz），而 167e6 / (1144 * 2432) = 60Hz，正好是面板
	 * 的原生刷新率。DSI 位时钟随之约为 1.0 GHz。
	 */
	.clock = 501000,
	.hdisplay = 1080,
	.hsync_start = 1080 + 26,
	.hsync_end = 1080 + 26 + 2,
	.htotal = 1080 + 26 + 2 + 36,
	.vdisplay = 2400,
	.vsync_start = 2400 + 12,
	.vsync_end = 2400 + 12 + 8,
	/* A31: 144Hz alignment -- panel scans at 144 Hz (0xBD=0x07),
	 * so make the mode 144 Hz too: 416400000 / (1144 * 2528)
	 * = 143.98 Hz. The DSI bit clock only depends on .clock and
	 * htotal, so it stays at 926 MHz and the PLL still locks.
	 */
	/*
	 * a31: 3041 lines so that 501000/(1144*3041) = 143.99 Hz.
	 *
	 * The DSI link rate in mainline msm is derived from .clock, not from
	 * htotal/vtotal. With .clock = 416400 the link only reaches
	 * ~769 Mbps/lane, versus the ~747 Mbps a 144 Hz compressed
	 * 1080x2400 stream needs - no headroom, so any large redraw saturates
	 * the DSC rate control and the panel shows noise. 501000 gives the
	 * vendor's 925.8 Mbps/lane. The 108 extra front-porch lines that used
	 * to hold the rate down are replaced by a vtotal that keeps the frame
	 * rate at 144 Hz without starving the link.
	 */
	.vtotal = 3041,
	.width_mm = 68,
	.height_mm = 150,
};

static int rm692e1_get_modes(struct drm_panel *panel,
			     struct drm_connector *connector)
{
	struct drm_display_mode *mode;

	mode = drm_mode_duplicate(connector->dev, &rm692e1_mode);
	if (!mode)
		return -ENOMEM;

	drm_mode_set_name(mode);
	mode->type = DRM_MODE_TYPE_DRIVER | DRM_MODE_TYPE_PREFERRED;
	connector->display_info.width_mm = mode->width_mm;
	connector->display_info.height_mm = mode->height_mm;
	drm_mode_probed_add(connector, mode);

	return 1;
}

/*
 * DMA the DSC picture parameter set to the panel, then switch compression on.
 *
 * Order matters: .prepare() has already sent the vendor ON sequence
 * (ending with SLPOUT/DISPON), mirroring the vendor driver which calls
 * dsi_panel_enable() first and dsi_panel_update_pps() afterwards.
 */
static int rm692e1_enable(struct drm_panel *panel)
{
	struct rm692e1_panel *ctx =
		container_of(panel, struct rm692e1_panel, panel);
	struct drm_dsc_picture_parameter_set pps;
	struct mipi_dsi_multi_context dsi_ctx = {
		.dsi = ctx->dsi,
	};

	/*
	 * 顺序不能变：先跑面板 ON 序列（SLPOUT + DISPON），再下发 PPS。
	 *
	 * 之前 ON 序列只在 prepare() 里，而 DPMS 关屏走 disable()->enable()，
	 * 结果面板被 off 之后再也没有被 on —— 唤醒后表现为背光暗/纯色/花屏。
	 */
	rm692e1_on(&dsi_ctx);

	/* 面板重新上电会回到默认刷新率，重新切到 144Hz */
	rm692e1_set_refresh(ctx, 144);

	drm_dsc_pps_payload_pack(&pps, &ctx->dsc);

	mipi_dsi_picture_parameter_set_multi(&dsi_ctx, &pps);

	mipi_dsi_compression_mode_ext_multi(&dsi_ctx, true,
					    MIPI_DSI_COMPRESSION_DSC, 0);

	/* 关屏会复位面板的亮度寄存器，把当前亮度重新发下去 */
	if (ctx->panel.backlight)
		backlight_update_status(ctx->panel.backlight);

	return dsi_ctx.accum_err;
}

static const struct drm_panel_funcs rm692e1_panel_funcs = {
	.prepare = rm692e1_prepare,
	.enable = rm692e1_enable,
	.disable = rm692e1_disable,
	.unprepare = rm692e1_unprepare,
	.get_modes = rm692e1_get_modes,
};

static int rm692e1_bl_update_status(struct backlight_device *bl)
{
	struct mipi_dsi_device *dsi = bl_get_data(bl);
	u16 brightness = backlight_get_brightness(bl);
	int ret;

	dsi->mode_flags &= ~MIPI_DSI_MODE_LPM;
	ret = mipi_dsi_dcs_set_display_brightness_large(dsi, brightness);
	dsi->mode_flags |= MIPI_DSI_MODE_LPM;

	return ret;
}

static const struct backlight_ops rm692e1_bl_ops = {
	.update_status = rm692e1_bl_update_status,
};

static struct backlight_device *
rm692e1_create_backlight(struct mipi_dsi_device *dsi)
{
	struct device *dev = &dsi->dev;
	const struct backlight_properties props = {
		.type = BACKLIGHT_RAW,
		.brightness = 1023,
		.max_brightness = 2047,
	};

	return devm_backlight_device_register(dev, dev_name(dev), dev, dsi,
					      &rm692e1_bl_ops, &props);
}

static int rm692e1_probe(struct mipi_dsi_device *dsi)
{
	struct device *dev = &dsi->dev;
	struct rm692e1_panel *ctx;
	int ret;

	ctx = devm_drm_panel_alloc(dev, struct rm692e1_panel, panel,
				   &rm692e1_panel_funcs,
				   DRM_MODE_CONNECTOR_DSI);
	if (IS_ERR(ctx))
		return PTR_ERR(ctx);

	ctx->supplies[0].supply = "vddio";
	ctx->supplies[1].supply = "vdd";
	ret = devm_regulator_bulk_get(dev, ARRAY_SIZE(ctx->supplies),
				      ctx->supplies);
	if (ret < 0)
		return dev_err_probe(dev, ret, "Failed to get regulators\n");

	ctx->reset_gpio = devm_gpiod_get_optional(dev, "reset", GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->reset_gpio))
		return dev_err_probe(dev, PTR_ERR(ctx->reset_gpio),
				     "Failed to get reset-gpios\n");

	ctx->dsi = dsi;
	mipi_dsi_set_drvdata(dsi, ctx);

	dsi->lanes = 4;
	dsi->format = MIPI_DSI_FMT_RGB888;
	/*
	 * RM692E1 is a command-mode panel (vendor: qcom,mdss-dsi-panel-type =
	 * "dsi_cmd_mode"). Do not set MIPI_DSI_MODE_VIDEO/_VIDEO_BURST here:
	 * those select the DSI video path and leave the host streaming pixels
	 * instead of pushing frames through the command FIFO.
	 */
	dsi->mode_flags = MIPI_DSI_MODE_LPM |
			  MIPI_DSI_MODE_DSC_ALL_SLICES_IN_PKT |

			  MIPI_DSI_CLOCK_NON_CONTINUOUS;

	/*
	 * Visionox RM692E1 HBM51: DSC 1.1, 1080x2400, 2 slices of 540x12,
	 * 10 bpc source compressed to 8 bpp. Derived fields (line_buf_depth,
	 * RC tables, offsets, delays) are intentionally left zero here: the
	 * DSI host fills them from dsi_populate_dsc_params().
	 */
	ctx->dsc.dsc_version_major = 1;
	ctx->dsc.dsc_version_minor = 1;

	ctx->dsc.pic_width = 1080;
	ctx->dsc.pic_height = 2400;
	ctx->dsc.slice_width = 540;
	ctx->dsc.slice_height = 12;
	ctx->dsc.slice_count = 2;

	ctx->dsc.bits_per_component = 10;
	ctx->dsc.bits_per_pixel = 8 << 4;
	ctx->dsc.block_pred_enable = true;
	ctx->dsc.convert_rgb = true;
	ctx->dsc.simple_422 = false;
	ctx->dsc.vbr_enable = false;

	dsi->dsc = &ctx->dsc;

	ctx->panel.prepare_prev_first = true;

	ctx->panel.backlight = rm692e1_create_backlight(dsi);
	if (IS_ERR(ctx->panel.backlight))
		return dev_err_probe(dev, PTR_ERR(ctx->panel.backlight),
				     "Failed to create backlight\n");

	ret = devm_drm_panel_add(dev, &ctx->panel);
	if (ret < 0)
		return ret;

	ret = mipi_dsi_attach(dsi);
	if (ret < 0) {
		dev_err(dev, "Failed to attach to DSI host: %d\n", ret);
		drm_panel_remove(&ctx->panel);
		return ret;
	}

	return 0;
}

static void rm692e1_remove(struct mipi_dsi_device *dsi)
{
	mipi_dsi_detach(dsi);
}

static const struct of_device_id rm692e1_of_match[] = {
	{ .compatible = "zte,p875a02-rm692e1" },
	{ }
};
MODULE_DEVICE_TABLE(of, rm692e1_of_match);

static struct mipi_dsi_driver rm692e1_driver = {
	.probe = rm692e1_probe,
	.remove = rm692e1_remove,
	.driver = {
		.name = "panel-zte-rm692e1",
		.of_match_table = rm692e1_of_match,
	},
};
module_mipi_dsi_driver(rm692e1_driver);

MODULE_DESCRIPTION("DRM panel driver for the ZTE Axon 30 Pro (RM692E1)");
MODULE_LICENSE("GPL");
