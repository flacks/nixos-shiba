// SPDX-License-Identifier: GPL-2.0-only
/* Temporary Android common kernel. Observe completed accesses only. */
#define __DISABLE_TRACE_MMIO__
#include <linux/device.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/timekeeping.h>
#include <linux/workqueue.h>
#include <trace/events/rwmmio.h>

#include "clock-observer.h"

enum shiba_window { GPH3, SOC, PHY, ELBI, NR_WINDOWS };
static const char shiba_names[] = "GSPE";
static void __iomem *shiba_base[NR_WINDOWS];
static DEFINE_RAW_SPINLOCK(shiba_lock);

struct shiba_event {
	u64 ns;
	u32 value;
	u16 offset;
	char win;
	char op;
};

static struct shiba_event shiba_events[384];
static unsigned int shiba_count;

void shiba_map(struct device *dev, const struct resource *res, void __iomem *ptr)
{
	enum shiba_window win;
	unsigned long flags;

	if (IS_ERR_OR_NULL(ptr))
		return;
	if (!strcmp(dev_name(dev), "13040000.pinctrl") &&
	    res->start == 0x13040000 && resource_size(res) == 0x1000)
		win = GPH3;
	else if (strcmp(dev_name(dev), "13120000.pcie"))
		return;
	else if (res->start == 0x13130000 && resource_size(res) == 0x5000)
		win = SOC;
	else if (res->start == 0x13160000 && resource_size(res) == 0x3000)
		win = PHY;
	else if (res->start == 0x13120000 && resource_size(res) == 0x2000)
		win = ELBI;
	else
		return;

	raw_spin_lock_irqsave(&shiba_lock, flags);
	WRITE_ONCE(shiba_base[win], ptr);
	raw_spin_unlock_irqrestore(&shiba_lock, flags);
	pr_notice("shiba-power mapped %c\n", shiba_names[win]);
}

void shiba_unmap(void __iomem *ptr)
{
	unsigned long flags;
	int i;

	raw_spin_lock_irqsave(&shiba_lock, flags);
	for (i = 0; i < NR_WINDOWS; i++)
		if (shiba_base[i] == ptr)
			WRITE_ONCE(shiba_base[i], NULL);
	raw_spin_unlock_irqrestore(&shiba_lock, flags);
}

static void shiba_record(enum shiba_window win, void __iomem *base, char op,
			 u16 offset, u32 value)
{
	struct shiba_event *e;
	unsigned long flags;

	raw_spin_lock_irqsave(&shiba_lock, flags);
	if (!base || base != shiba_base[win] || shiba_count == ARRAY_SIZE(shiba_events))
		goto out;
	if (op == 'R' && shiba_count) {
		e = &shiba_events[shiba_count - 1];
		if (e->op == op && e->offset == offset && e->value == value)
			goto out;
	}
	e = &shiba_events[shiba_count++];
	e->ns = ktime_get_mono_fast_ns();
	e->win = shiba_names[win];
	e->op = op;
	e->offset = offset;
	e->value = value;
out:
	raw_spin_unlock_irqrestore(&shiba_lock, flags);
}

static void shiba_pins(char op, unsigned long addr, u32 value)
{
	void __iomem *base = READ_ONCE(shiba_base[GPH3]);
	unsigned long off = addr - (unsigned long)base;

	/* PERST, CLKREQ, WL_REG_ON and WL_DEV_WAKE. Exclude GPS pins 2 and 3. */
	if (off == 4)
		shiba_record(GPH3, base, op, off, value & 0x33);
	else if (!off || (op == 'W' && (off == 8 || off == 12)))
		shiba_record(GPH3, base, op, off, value & 0xff00ff);
}

static void shiba_write(void *data, unsigned long caller, unsigned long parent,
			u64 val, u8 width, volatile void __iomem *addr)
{
	void __iomem *base;
	unsigned long off;

	if (width != 32)
		return;
	shiba_pins('W', (unsigned long)addr, val);
	base = READ_ONCE(shiba_base[SOC]);
	if ((unsigned long)addr - (unsigned long)base == 0x4000)
		shiba_record(SOC, base, 'W', 0x4000, val);
	base = READ_ONCE(shiba_base[PHY]);
	off = (unsigned long)addr - (unsigned long)base;
	if (off == 0x032c || (off == 0x000c && val == 0xa))
		shiba_record(PHY, base, 'W', off, val);
	base = READ_ONCE(shiba_base[ELBI]);
	off = (unsigned long)addr - (unsigned long)base;
	if (off == 0x0054 || off == 0x03a4 || off == 0x1078)
		shiba_record(ELBI, base, 'W', off, val);
}

static void shiba_read(void *data, unsigned long caller, unsigned long parent,
		       u64 val, u8 width, const volatile void __iomem *addr)
{
	if (width == 32)
		shiba_pins('R', (unsigned long)addr, val);
}

static void shiba_report(struct work_struct *work);
static DECLARE_DELAYED_WORK(shiba_work, shiba_report);

static void shiba_report(struct work_struct *work)
{
	static unsigned int sent, rounds;
	struct shiba_event e;
	unsigned long flags;
	unsigned int limit;

	raw_spin_lock_irqsave(&shiba_lock, flags);
	limit = min(shiba_count, sent + 32);
	raw_spin_unlock_irqrestore(&shiba_lock, flags);
	/* Entries are immutable after publication under shiba_lock. */
	while (sent < limit) {
		e = shiba_events[sent];
		pr_notice("shiba-power %03u %llu %c%c %04x %08x\n",
			  sent++, e.ns, e.win, e.op, e.offset, e.value);
	}
	if (++rounds < 90 && sent < ARRAY_SIZE(shiba_events)) {
		schedule_delayed_work(&shiba_work, HZ);
		return;
	}
	unregister_trace_rwmmio_post_read(shiba_read, NULL);
	unregister_trace_rwmmio_post_write(shiba_write, NULL);
	tracepoint_synchronize_unregister();
	pr_notice("shiba-power stopped sent=%u count=%u\n", sent, shiba_count);
}

static int __init shiba_power_init(void)
{
	int ret;

	ret = register_trace_rwmmio_post_write(shiba_write, NULL);
	if (ret)
		return ret;
	ret = register_trace_rwmmio_post_read(shiba_read, NULL);
	if (ret) {
		unregister_trace_rwmmio_post_write(shiba_write, NULL);
		return ret;
	}
	pr_notice("shiba-power armed\n");
	schedule_delayed_work(&shiba_work, HZ);
	return 0;
}
late_initcall(shiba_power_init);
