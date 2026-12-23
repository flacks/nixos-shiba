/* SPDX-License-Identifier: GPL-2.0-only */
/* Read-only channel 1 checks for a temporary Pixel 8 Android common build. */
#include <linux/init.h>
#include <linux/io.h>
#include <linux/of_address.h>
#include "shutdown-observer.h"

static void __iomem *shiba_off_word;

static int __init shiba_off_init(void)
{
	struct device_node *port, *pmu;
	struct resource res;
	u32 offset;

	if (!of_machine_is_compatible("google,ZUMA SHIBA"))
		return -ENODEV;
	port = of_find_node_by_path("/pcie@13120000");
	if (!port)
		return -ENODEV;
	if (of_device_is_compatible(port, "samsung,exynos-pcie-rc") &&
	    !of_property_read_u32(port, "pmu-offset", &offset) && offset == 0x3ec8) {
		pmu = of_parse_phandle(port, "samsung,syscon-phandle", 0);
		if (pmu && of_device_is_compatible(pmu, "samsung,gs101-pmu") &&
		    !of_address_to_resource(pmu, 0, &res) && res.start == 0x15460000 &&
		    resource_size(&res) == 0x10000)
			shiba_off_word = ioremap(res.start + offset, sizeof(u32));
		of_node_put(pmu);
	}
	of_node_put(port);
	if (!shiba_off_word)
		return -ENODEV;

	pr_notice("shiba-off init %08x\n", readl(shiba_off_word));
	return 0;
}
late_initcall(shiba_off_init);

/* Keep the mapping through syscore shutdown. No dependency on the PCIe driver. */
void shiba_off_sample(const char *cmd, const char *phase)
{
	if (shiba_off_word && cmd && !strcmp(cmd, "bootloader"))
		pr_err("shiba-off %s %08x\n", phase, readl(shiba_off_word));
}
