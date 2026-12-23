// SPDX-License-Identifier: GPL-2.0-only
/* Temporary stock GKI only. Sample the always-on channel 1 control word. */
#include <linux/device.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/of_address.h>
#include <linux/suspend.h>
#include <trace/events/power.h>

#define SHIBA_LIMIT 32

static struct device_node *shiba_port;
static void __iomem *shiba_word;

struct shiba_pair {
	u32 before;
	u32 after;
	int error;
	bool started;
};

struct shiba_record {
	struct shiba_pair suspend;
	struct shiba_pair resume;
	u32 first, down, up, last;
	unsigned int entries, exits;
};

static struct shiba_record shiba_sample, shiba_records[SHIBA_LIMIT];

static unsigned int shiba_cycle;
static enum { ISO_IDLE, ISO_SUSPENDING, ISO_BETWEEN, ISO_RESUMING } shiba_phase;

static bool shiba_match(struct device *dev)
{
	return dev->of_node == shiba_port && !strcmp(dev_name(dev), "13120000.pcie");
}

/* The PM core serializes one device's callbacks and joins workers at each boundary. */
static void shiba_begin(void *unused, struct device *dev, const char *ops, int event)
{
	struct shiba_pair *pair;

	if (!shiba_match(dev) || !ops || strncmp(ops, "noirq ", 6))
		return;
	if (shiba_phase == ISO_SUSPENDING && event == PM_EVENT_SUSPEND)
		pair = &shiba_sample.suspend;
	else if (shiba_phase == ISO_RESUMING && event == PM_EVENT_RESUME)
		pair = &shiba_sample.resume;
	else
		return;

	pair->started = true;
	pair->before = readl(shiba_word);
}

static void shiba_end(void *unused, struct device *dev, int error)
{
	struct shiba_pair *pair;

	if (!shiba_match(dev) || (shiba_phase != ISO_SUSPENDING && shiba_phase != ISO_RESUMING))
		return;
	pair = shiba_phase == ISO_SUSPENDING ? &shiba_sample.suspend : &shiba_sample.resume;
	if (!pair->started)
		return;
	pair->after = readl(shiba_word);
	pair->error = error;
	pair->started = false;
}

/* Keep the serial console quiet until resume_console() has finished. */
static void shiba_report(void)
{
	static unsigned int sent, early;

	if (!shiba_cycle && early < 4) {
		early++;
		pr_err("shiba-noirq early %u\n", early);
	}
	while (sent < shiba_cycle) {
		const struct shiba_record *record = &shiba_records[sent++];
		const struct shiba_pair *s = &record->suspend;
		const struct shiba_pair *r = &record->resume;

		/* Use the same UART priority as the stock suspend diagnostics. */
		pr_err("shiba-iso %02u %08x S %08x %08x %d gap %08x %08x R %08x %08x %d %08x mem %u %u\n",
		       sent, record->first, s->before, s->after, s->error, record->down,
		       record->up, r->before, r->after, r->error, record->last,
		       record->entries, record->exits);
	}
}

static void shiba_boundary(void *unused, const char *action, int val, bool start)
{
	struct shiba_pair absent = { .before = U32_MAX, .after = U32_MAX, .error = -ENODATA };

	if (!action)
		return;
	if (!strcmp(action, "dpm_suspend_noirq") && val == PM_EVENT_SUSPEND) {
		if (start) {
			shiba_phase = ISO_IDLE;
			if (shiba_cycle == SHIBA_LIMIT)
				return;
			memset(&shiba_sample, 0, sizeof(shiba_sample));
			shiba_sample.suspend = absent;
			shiba_sample.resume = absent;
			shiba_sample.first = readl(shiba_word);
			shiba_phase = ISO_SUSPENDING;
		} else if (shiba_phase == ISO_SUSPENDING) {
			shiba_sample.down = readl(shiba_word);
			shiba_phase = ISO_BETWEEN;
		}
	} else if (shiba_phase == ISO_BETWEEN && !strcmp(action, "machine_suspend") &&
		   val == PM_SUSPEND_MEM) {
		/* Count calls only. Do not access the hardware in the firmware path. */
		if (start)
			shiba_sample.entries++;
		else
			shiba_sample.exits++;
	} else if (!strcmp(action, "dpm_resume_noirq") && val == PM_EVENT_RESUME) {
		if (start && shiba_phase == ISO_BETWEEN) {
			shiba_sample.up = readl(shiba_word);
			shiba_phase = ISO_RESUMING;
		} else if (!start && shiba_phase == ISO_RESUMING) {
			shiba_phase = ISO_IDLE;
			shiba_sample.last = readl(shiba_word);
			shiba_records[shiba_cycle++] = shiba_sample;
		}
	} else if (!strcmp(action, "resume_console") && !start) {
		shiba_report();
	}
}

static int __init shiba_isolation_init(void)
{
	struct device_node *pmu;
	struct resource res;
	u32 offset;
	int ret = -ENODEV;

	if (!of_machine_is_compatible("google,ZUMA SHIBA"))
		return -ENODEV;
	shiba_port = of_find_node_by_path("/pcie@13120000");
	if (!shiba_port)
		return -ENODEV;
	if (!of_device_is_compatible(shiba_port, "samsung,exynos-pcie-rc") ||
	    of_property_read_u32(shiba_port, "pmu-offset", &offset) || offset != 0x3ec8)
		goto put_port;
	pmu = of_parse_phandle(shiba_port, "samsung,syscon-phandle", 0);
	if (pmu && of_device_is_compatible(pmu, "samsung,gs101-pmu") &&
	    !of_address_to_resource(pmu, 0, &res) && res.start == 0x15460000 &&
	    resource_size(&res) == 0x10000)
		shiba_word = ioremap(res.start + offset, sizeof(u32));
	of_node_put(pmu);
	if (!shiba_word)
		goto put_port;

	ret = register_trace_device_pm_callback_start(shiba_begin, NULL);
	if (ret)
		goto unmap;
	ret = register_trace_device_pm_callback_end(shiba_end, NULL);
	if (ret)
		goto unregister_begin;
	ret = register_trace_suspend_resume(shiba_boundary, NULL);
	if (ret)
		goto unregister_end;
	pr_notice("shiba-iso armed 3ec8\n");
	return 0;

unregister_end:
	unregister_trace_device_pm_callback_end(shiba_end, NULL);
unregister_begin:
	unregister_trace_device_pm_callback_start(shiba_begin, NULL);
	tracepoint_synchronize_unregister();
unmap:
	iounmap(shiba_word);
put_port:
	of_node_put(shiba_port);
	return ret;
}
late_initcall(shiba_isolation_init);
