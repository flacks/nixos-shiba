// SPDX-License-Identifier: GPL-2.0-only
/* Temporary Android common kernel test. Build separately from lib/devres.c. */
#define __DISABLE_TRACE_MMIO__
#include <linux/device.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/workqueue.h>
#include <trace/events/rwmmio.h>

#include "clock-observer.h"

enum shiba_window { SOC, UDBG, PHY, ELBI, PCS, NR_WINDOWS };
static void __iomem *shiba_base[NR_WINDOWS];
static DEFINE_RAW_SPINLOCK(shiba_lock);

struct shiba_event {
	u32 value;
	union {
		u32 level;
		u32 gate;
	};
	u32 source;
	u16 offset;
	char op;
};

#ifdef SHIBA_ELBI_TRACE
#ifdef SHIBA_PHY_GATE_READBACK
#error "ELBI tracing must not issue MMIO reads"
#endif
static struct shiba_event shiba_events[512];
#else
static struct shiba_event shiba_events[128];
#endif
static unsigned int shiba_count;
static bool shiba_full;

void shiba_map(struct device *dev, const struct resource *res, void __iomem *ptr)
{
	unsigned long flags;
	enum shiba_window win;

	if (IS_ERR_OR_NULL(ptr) || strcmp(dev_name(dev), "13120000.pcie"))
		return;
	if (res->start == 0x13130000 && resource_size(res) == 0x5000)
		win = SOC;
	else if (res->start == 0x13150000 && resource_size(res) == 0xd000)
		win = UDBG;
	else if (res->start == 0x13160000 && resource_size(res) == 0x3000)
		win = PHY;
#ifdef SHIBA_ELBI_TRACE
	else if (res->start == 0x13120000 && resource_size(res) == 0x2000)
		win = ELBI;
	else if (res->start == 0x13140000 && resource_size(res) == 0x5000)
		win = PCS;
#endif
	else
		return;

	raw_spin_lock_irqsave(&shiba_lock, flags);
	WRITE_ONCE(shiba_base[win], ptr);
	raw_spin_unlock_irqrestore(&shiba_lock, flags);
	pr_notice("shiba-clk mapped %u\n", win);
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
	struct shiba_event e = { .op = op, .offset = offset, .value = value };
	unsigned long flags;

	raw_spin_lock_irqsave(&shiba_lock, flags);
	if (!base || base != shiba_base[win] || shiba_full)
		goto out;
	if (op == 'R' && win != ELBI && shiba_count) {
		struct shiba_event *last = &shiba_events[shiba_count - 1];

		if (last->op == op && last->offset == offset && last->value == value)
			goto out;
	}
	if (shiba_count == ARRAY_SIZE(shiba_events)) {
		shiba_full = true;
		goto out;
	}
#ifndef SHIBA_ELBI_TRACE
	/*
	 * Read only during the driver's own write to this window. Tracing
	 * is off for this file so the reads cannot re-enter the callbacks.
	 */
	if (win == SOC) {
		e.level = readl(base + 0x4000);
		e.source = readl(base + 0x4004);
	}
#ifdef SHIBA_PHY_GATE_READBACK
	if (win == PHY && offset == 0x032c && (op == 'B' || op == 'A'))
		e.gate = readl(base + 0x032c);
#endif
#endif
	shiba_events[shiba_count++] = e;
out:
	raw_spin_unlock_irqrestore(&shiba_lock, flags);
}

#ifdef SHIBA_ELBI_TRACE
/* Observe only the driver's own accesses, including any reset reads. */
static void shiba_elbi(char op, unsigned long addr, u32 value)
{
	void __iomem *base = READ_ONCE(shiba_base[ELBI]);
	unsigned long off = addr - (unsigned long)base;

	switch (off) {
	case 0x0054: /* LTSSM */
	case 0x0080: /* device type */
	case 0x03a0: /* link-down reset selection */
	case 0x03a4: /* soft reset */
	case 0x03d8: /* slave pending NAK */
	case 0x1078: /* end of PHY setup */
	case 0x1400:
	case 0x1404:
	case 0x1408: /* PMA resets */
		shiba_record(ELBI, base, op, off, value);
		break;
	}
}
#endif

static void shiba_write(void *data, unsigned long caller, unsigned long parent,
			u64 val, u8 width, volatile void __iomem *addr)
{
	void __iomem *base;
	unsigned long off;

	if (width != 32)
		return;
#ifdef SHIBA_ELBI_TRACE
	if (!data)
		return;
	shiba_elbi('W', (unsigned long)addr, val);
	base = READ_ONCE(shiba_base[SOC]);
	off = (unsigned long)addr - (unsigned long)base;
	if (off == 0x4000 || off == 0x4004)
		shiba_record(SOC, base, 'W', off, val);
	base = READ_ONCE(shiba_base[UDBG]);
	off = (unsigned long)addr - (unsigned long)base;
	if (off == 0xc700 || off == 0xc800)
		shiba_record(UDBG, base, 'W', off, val);

	/* Keep only offsets for calibration, including repeated writes. */
	base = READ_ONCE(shiba_base[PHY]);
	off = (unsigned long)addr - (unsigned long)base;
	if (off == 0x032c)
		shiba_record(PHY, base, 'W', off, val);
	else if (off < 0x3000 && !(off & 3))
		shiba_record(PHY, base, 'P', off, 0);
	base = READ_ONCE(shiba_base[PCS]);
	off = (unsigned long)addr - (unsigned long)base;
	if (off < 0x5000 && !(off & 3))
		shiba_record(PCS, base, 'C', off, 0);
#else
	base = READ_ONCE(shiba_base[SOC]);
	off = (unsigned long)addr - (unsigned long)base;
	if (off == 0x4000 || off == 0x4004) {
		shiba_record(SOC, base, data ? 'A' : 'B', off, val);
		return;
	}
	base = READ_ONCE(shiba_base[UDBG]);
	if (data && (unsigned long)addr - (unsigned long)base == 0xc700)
		shiba_record(UDBG, base, 'W', 0xc700, val);
	base = READ_ONCE(shiba_base[PHY]);
	if ((unsigned long)addr - (unsigned long)base != 0x032c)
		return;
#ifdef SHIBA_PHY_GATE_READBACK
	shiba_record(PHY, base, data ? 'A' : 'B', 0x032c, val);
#else
	if (data)
		shiba_record(PHY, base, 'W', 0x032c, val);
#endif
#endif
}

static void shiba_read(void *data, unsigned long caller, unsigned long parent,
		       u64 val, u8 width, const volatile void __iomem *addr)
{
	void __iomem *base;
	unsigned long off;

	if (width != 32)
		return;
#ifdef SHIBA_ELBI_TRACE
	shiba_elbi('R', (unsigned long)addr, val);
#endif
	base = READ_ONCE(shiba_base[UDBG]);
	if ((unsigned long)addr - (unsigned long)base == 0xc734)
		shiba_record(UDBG, base, 'R', 0xc734, val & BIT(2));
	base = READ_ONCE(shiba_base[PHY]);
	off = (unsigned long)addr - (unsigned long)base;
	if (off == 0x0a80 || off == 0x15c0 || off == 0x140c)
		shiba_record(PHY, base, 'R', off,
			     val & (off == 0x0a80 ? BIT(0) : off == 0x15c0 ? BIT(4) : BIT(7)));
}

static void shiba_report(struct work_struct *work);
static DECLARE_DELAYED_WORK(shiba_work, shiba_report);

static void shiba_report(struct work_struct *work)
{
	static unsigned int sent, rounds;
	unsigned int limit = ARRAY_SIZE(shiba_events);
	struct shiba_event e;
	unsigned long flags;
	bool done;

#ifdef SHIBA_ELBI_TRACE
	/* Bound serial traffic per worker invocation during Android startup. */
	limit = sent + 32;
#endif
	while (sent < limit) {
		raw_spin_lock_irqsave(&shiba_lock, flags);
		done = sent == shiba_count;
		if (!done)
			e = shiba_events[sent];
		raw_spin_unlock_irqrestore(&shiba_lock, flags);
		if (done)
			break;
		if (e.op == 'P' || e.op == 'C') {
			pr_notice("shiba-clk %03u %c %04x\n", sent++, e.op, e.offset);
			continue;
		}
		pr_notice("shiba-clk %03u %c %04x %08x %08x %08x\n",
			  sent++, e.op, e.offset, e.value, e.level, e.source);
	}
	if (++rounds < 600 && sent < ARRAY_SIZE(shiba_events)) {
		schedule_delayed_work(&shiba_work, HZ);
		return;
	}
	unregister_trace_rwmmio_post_read(shiba_read, NULL);
	unregister_trace_rwmmio_post_write(shiba_write, &shiba_work);
#ifndef SHIBA_ELBI_TRACE
	unregister_trace_rwmmio_write(shiba_write, NULL);
#endif
	pr_notice("shiba-clk stopped count=%u\n", sent);
}

static int __init shiba_clock_init(void)
{
	int ret;

#ifndef SHIBA_ELBI_TRACE
	ret = register_trace_rwmmio_write(shiba_write, NULL);
	if (ret)
		return ret;
#endif
	ret = register_trace_rwmmio_post_write(shiba_write, &shiba_work);
	if (ret)
		goto pre;
	ret = register_trace_rwmmio_post_read(shiba_read, NULL);
	if (ret)
		goto post;
	pr_notice("shiba-clk armed\n");
#ifdef SHIBA_ELBI_TRACE
	pr_notice("shiba-clk passive ELBI\n");
#endif
#ifdef SHIBA_PHY_GATE_READBACK
	pr_notice("shiba-clk gate readback\n");
#endif
	schedule_delayed_work(&shiba_work, HZ);
	return 0;
post:
	unregister_trace_rwmmio_post_write(shiba_write, &shiba_work);
pre:
#ifndef SHIBA_ELBI_TRACE
	unregister_trace_rwmmio_write(shiba_write, NULL);
#endif
	return ret;
}
late_initcall(shiba_clock_init);
