// SPDX-License-Identifier: GPL-2.0-only
/*
 * A31: minimal stub codec.
 *
 * The vendor's ADSP firmware owns the WCD938x (SWR) and configures it on its
 * own. The AP only needs a codec DAI to build the ASoC card around the DSP
 * AFE port, so use this stub instead of the host-side wcd938x driver.
 */
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/of.h>
#include <sound/soc.h>

static const struct snd_soc_dai_ops msm_stub_dai_ops = {
};

static struct snd_soc_dai_driver msm_stub_dai[] = {
	{
		.name = "msm-stub-rx",
		.id = 0,
		.ops = &msm_stub_dai_ops,
		.playback = {
			.stream_name = "Playback",
			.rates = SNDRV_PCM_RATE_8000_48000,
			.formats = SNDRV_PCM_FMTBIT_S16_LE | SNDRV_PCM_FMTBIT_S24_LE,
			.channels_min = 1,
			.channels_max = 2,
			.rate_min = 8000,
			.rate_max = 48000,
		},
	},
	{
		.name = "msm-stub-tx",
		.id = 1,
		.ops = &msm_stub_dai_ops,
		.capture = {
			.stream_name = "Capture",
			.rates = SNDRV_PCM_RATE_8000_48000,
			.formats = SNDRV_PCM_FMTBIT_S16_LE | SNDRV_PCM_FMTBIT_S24_LE,
			.channels_min = 1,
			.channels_max = 2,
			.rate_min = 8000,
			.rate_max = 48000,
		},
	},
};

static const struct snd_soc_component_driver msm_stub_component = {
	.name = "msm-stub-codec",
	.endianness = 1,
};

static int msm_stub_probe(struct platform_device *pdev)
{
	return devm_snd_soc_register_component(&pdev->dev, &msm_stub_component,
					       msm_stub_dai, ARRAY_SIZE(msm_stub_dai));
}

static const struct of_device_id msm_stub_dt_match[] = {
	{ .compatible = "qcom,msm-stub-codec" },
	{ }
};
MODULE_DEVICE_TABLE(of, msm_stub_dt_match);

static struct platform_driver msm_stub_driver = {
	.driver = {
		.name = "msm-stub-codec",
		.of_match_table = msm_stub_dt_match,
	},
	.probe = msm_stub_probe,
};
module_platform_driver(msm_stub_driver);

MODULE_DESCRIPTION("A31 stub codec for DSP-driven audio");
MODULE_LICENSE("GPL");
