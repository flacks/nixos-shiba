// SPDX-License-Identifier: GPL-2.0-only
/* Single-vector MSI receiver. Registers, IRQ delivery and domains are local mocks. */
#include <stdint.h>
#include <string.h>
#include <errno.h>
#include <stdbool.h>
#include <assert.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <sys/types.h>
#include "radio-model.h"

#if defined(CONFIG_SHIBA_WLAN_FREEZER_TEST) || defined(CONFIG_SHIBA_RAM_WLAN_COMPARE)
#define TEST_FREEZER
#endif

typedef uint32_t u32;
typedef uint16_t u16;
#define PCI_MSI_FLAGS 2
#define PCI_COMMAND 4
#define PCI_COMMAND_MEMORY 2
#define PCI_BUS_FLAGS_NO_MSI 0x20

typedef int irqreturn_t;
#define __iomem
#define BIT(b) (1u << (b))
#define U32_MAX UINT32_MAX
#define IORESOURCE_MEM 1
#define DOMAIN_BUS_PCI_MSI 9
#define MAX_MSI_CTRLS 8
#define MAX_MSI_IRQS_PER_CTRL 32
#define MSI_REG_CTRL_BLOCK_SIZE 12
#define PCIE_MSI_ADDR_LO 0x820
#define PCIE_MSI_ADDR_HI 0x824
#define PCIE_MSI_INTR0_ENABLE 0x828
#define PCIE_MSI_INTR0_MASK 0x82c
#define PCIE_MSI_INTR0_STATUS 0x830
#define IRQ_TYPE_LEVEL_HIGH 4
#define IRQF_SHARED 1
#define IRQF_TRIGGER_HIGH 2
#define IRQF_NO_THREAD 4
#define IRQ_NONE 0
#define IRQ_HANDLED 1
#define READ_ONCE(a) (a)
#define WRITE_ONCE(a, b) ((a) = (b))
#define IS_ERR_OR_NULL(a) (!(a))
#define dev_err(dev, msg) (++errors)
#define resource_size(r) ((r)->size)
struct device_node {
	u32 channel, separate;
	int disabled;
};
struct device {
	struct device_node *of_node;
	void *domain;
	void *drvdata;
};
struct platform_device {
	struct device dev;
};
struct resource {
	u32 start, size;
};
struct dw_pcie_rp {
	u32 irq_mask[8], cfg0_base, msi_data, msi_irq_in_use[8], num_vectors;
	int irq, lock, msi_irq[8];
	bool use_imsi_rx;
	void *irq_domain;
};
struct dw_pcie {
	struct device *dev;
	struct dw_pcie_rp pp;
	void *dbi_base;
};
static struct device_node np = { .channel = 1 };
static struct platform_device pdev = { .dev.of_node = &np };
/* Fixed public SoC resources, unrelated to any host or handset mappings. */
static struct resource cfg = { 0x60ffe000, 0x2000 },
		       ctrl = { 0x13120000, 0x2000 },
		       bridge = { 0x13400000, 0x381000 };
static u32 dbi[0x900 / 4], elbi[0x20 / 4], saved[0x900 / 4], orig[0x20 / 4];

static int errors, writes, drop, domain, attached, dispatch, bad_irq,
	bad_domain, alloc, other, mutate;
static unsigned int samples;
static irqreturn_t (*handler)(int, void *);
static void *data;

static u32 readl(void *p)
{
	samples++;
	return *(u32 *)p;
}

static void writel(u32 v, void *p)
{
	u32 *word = p;
	assert(attached || !domain);
	if (p == &elbi[8 / 4])
		assert(v == BIT(17));
	else if (p == &elbi[0x18 / 4])
		assert(!((*word ^ v) & ~BIT(17)));
	else if (p == &dbi[0x828 / 4] || p == &dbi[0x82c / 4])
		assert(!((*word ^ v) & ~BIT(0)));
	else
		assert(p == &dbi[0x820 / 4] || p == &dbi[0x824 / 4]);
	if (++writes == drop)
		return;
	if (p == &elbi[8 / 4])
		*word &= ~v;
	else
		*word = v;
}

static int of_property_read_u32(struct device_node *n, const char *k, u32 *v)
{
	*v = !strcmp(k, "ch-num") ? n->channel : n->separate;
	return 0;
}

static int of_property_match_string(struct device_node *n, const char *k,
				    const char *v)
{
	assert(!strcmp(k, "use-msi") && !strcmp(v, "true"));
	return n->disabled;
}

static bool of_property_present(struct device_node *n, const char *k)
{
	return !strcmp(k, "separated-msi") && n->separate;
}

static struct resource *platform_get_resource_byname(struct platform_device *p,
						     int t, const char *k)
{
	assert(p == &pdev && t == IORESOURCE_MEM);
	return !strcmp(k, "dbi")    ? &bridge :
	       !strcmp(k, "config") ? &cfg :
				      &ctrl;
}

static int platform_get_irq(struct platform_device *p, int n)
{
	assert(p == &pdev && !n);
	return 77;
}

struct irq_data {
	int hwirq;
};
static struct irq_data irqd = { 471 };
static struct irq_data *irq_get_irq_data(int n)
{
	assert(n == 77);
	return irqd.hwirq ? &irqd : NULL;
}

static int irqd_to_hwirq(struct irq_data *id)
{
	return id->hwirq;
}

struct irq_domain;
struct pci_dev;
struct pci_bus {
	struct pci_dev *self;
	struct device dev;
	unsigned int bus_flags;
};
struct pci_dev {
	struct device dev;
	struct pci_bus *bus;
	u32 msi_cap;
};
static struct pci_dev ep, port;
static struct pci_bus root, child;
static unsigned int bad_config, drift, reads;

static struct irq_domain *dev_get_msi_domain(struct device *dev)
{
	return dev->domain;
}

static int pci_read_config_word(struct pci_dev *dev, int offset, u16 *v)
{
	assert(dev == &ep || dev == &port);
	assert(offset == 4 || offset == (dev == &ep ? 0x5a : 0x52));
	++reads;
	if (reads == bad_config)
		return -EIO;
	*v = offset == 4 ? 2 : 0x8a;
	if (reads == drift)
		*v |= offset == 4 ? 4 : 1;
	return 0;
}

static int irq_get_trigger_type(int n)
{
	assert(n == 77);
	return IRQ_TYPE_LEVEL_HIGH;
}

static int irq_find_matching_host(struct device_node *n, int bus)
{
	assert(n == &np && bus == DOMAIN_BUS_PCI_MSI);
	return domain || other;
}

static int irq_find_mapping(void *d, int hw)
{
	assert(d == &domain && !hw);
	return alloc;
}

static int pci_msi_enabled(void)
{
	return 1;
}

static void bitmap_set(u32 *b, int pos, int len)
{
	assert(pos == 1 && len == 31);
	*b = ~1U;
}

static int test_bit(int n, u32 *b)
{
	return *b & BIT(n);
}

static void raw_spin_lock_init(int *l)
{
	*l = 0;
}

static unsigned int acquisitions;

static int *lock(int *l)
{
	assert(!(*l)++);
	acquisitions++;
	return l;
}

static void unlock(int **l)
{
	assert((*(*l))-- == 1);
}

#define guard(type) int *held __attribute__((cleanup(unlock))) = lock
#define scoped_guard(type, ptr) \
	for (int *held = lock(ptr); held; unlock(&held), held = NULL)
static int dw_pcie_msi_host_init(struct dw_pcie_rp *pp)
{
	assert(pp->msi_irq[0] == -ENODEV && pp->use_imsi_rx &&
	       pp->num_vectors == 32);
	assert(pp->cfg0_base == cfg.start && pp->msi_irq_in_use[0] == ~1U &&
	       !domain);
	if (bad_domain)
		return -ENOMEM;
	domain = 1;
	pp->irq_domain = &domain;
	pp->msi_data = cfg.start;
	pp->irq_mask[0] = ~0u;
	return 0;
}

static void dw_pcie_free_msi(struct dw_pcie_rp *pp)
{
	assert(!attached && !pp->lock && domain && !alloc &&
	       pp->irq_domain == &domain);
	domain = 0;
}

static int request_irq(int irq, irqreturn_t (*fn)(int, void *), int flags,
		       const char *name, void *ctx)
{
	assert(irq == 77 && domain && !attached && flags == 7 && name && ctx);
	if (bad_irq)
		return -EBUSY;
	attached = 1;
	handler = fn;
	data = ctx;
	assert(handler(irq, data) == IRQ_NONE);
	if (mutate)
		dbi[0x82c / 4] ^= 0x200;
	return 0;
}

static void free_irq(int irq, void *p)
{
	assert(irq == 77 && domain && p == data && attached);
	assert(handler(irq, data) == IRQ_NONE);
	attached = 0;
}

static void dw_handle_msi_irq(struct dw_pcie_rp *pp)
{
	assert(domain && attached && alloc && !pp->lock);
	assert(!(elbi[8 / 4] & BIT(17)) && (dbi[0x830 / 4] & 1));
	dispatch++;
	dbi[0x830 / 4] &= ~1U;
}

#define IS_ENABLED(x) IS_ENABLED_##x
#ifdef CONFIG_SHIBA_WLAN_CLIENT
#define IS_ENABLED_CONFIG_SHIBA_WLAN_CLIENT 1
#else
#define IS_ENABLED_CONFIG_SHIBA_WLAN_CLIENT 0
#endif
#include "shiba-wlan-msi.h"

static struct shiba_wlan_msi m;

static void reset(void)
{
	assert(!attached && !domain && !alloc);
	memset(&m, 0, sizeof(m));
	memset(dbi, 0, sizeof(dbi));
	memset(elbi, 0, sizeof(elbi));
	dbi[0] = 0xa5a5144d;
	dbi[0x820 / 4] = 0xabcde000;
	dbi[0x824 / 4] = 0x34;
	dbi[0x82c / 4] = 0xfe004040;
	elbi[8 / 4] = BIT(24) | BIT(16);
	elbi[0x18 / 4] = BIT(22) | BIT(16);
	memcpy(saved, dbi, sizeof(dbi));
	memcpy(orig, elbi, sizeof(elbi));
	errors = writes = drop = dispatch = bad_irq = bad_domain = other =
		mutate = 0;
	bad_config = drift = reads = 0;
	ep = (struct pci_dev){ .dev.domain = &domain,
			       .msi_cap = 0x58,
			       .bus = &child };
	port = (struct pci_dev){ .dev.domain = &domain,
				 .msi_cap = 0x50,
				 .bus = &root };
	root = (struct pci_bus){ .dev.domain = &domain,
				 .bus_flags = PCI_BUS_FLAGS_NO_MSI };
	child = (struct pci_bus){ .dev.domain = &domain,
				  .bus_flags = PCI_BUS_FLAGS_NO_MSI,
				  .self = &port };
	irqd.hwirq = 471;
}

static int start(void)
{
	return shiba_wlan_msi_start(&pdev, &m, dbi, elbi);
}

static int stop(void)
{
	return shiba_wlan_msi_stop(&m);
}

static void verify(void)
{
	assert(!attached && !domain && !m.pci.pp.irq_domain && !m.armed);
	assert(!memcmp(dbi, saved, sizeof(dbi)) &&
	       !memcmp(elbi, orig, sizeof(elbi)));
	assert(!stop());
}

static void receiver_cases(void)
{
	/* Normal client traffic raises MSI. Transport preflight must be quiet. */
	const int after_event = IS_ENABLED(CONFIG_SHIBA_WLAN_CLIENT) ? 0 : -EIO;

	reset();
	assert(!start() && writes == 5 && start() == -EBUSY);
	assert(handler(77, &m) == IRQ_NONE && writes == 5);
	struct dw_pcie_rp *pp = &m.pci.pp;
	alloc = 1;
	assert(stop() == -EBUSY && attached);
	pp->msi_irq_in_use[0] |= 1;
	alloc = 0;
	assert(stop() == -EBUSY && attached);
	alloc = 1;
	pp->irq_mask[0] &= ~1u;
	dbi[0x82c / 4] &= ~1u;
	elbi[8 / 4] |= BIT(17);
	dbi[0x830 / 4] |= 1 | 0x40;
	assert(handler(77, &m) == IRQ_HANDLED && dispatch == 1 && writes == 8);
	assert(dbi[0x830 / 4] == 0x40 && elbi[8 / 4] == orig[8 / 4] &&
	       dbi[0x82c / 4] == saved[0x82c / 4]);
	dbi[0x830 / 4] = 0;
	pp->irq_mask[0] |= 1;
	dbi[0x82c / 4] |= 1;
	elbi[8 / 4] |= BIT(17);
	assert(handler(77, &m) == IRQ_HANDLED && dispatch == 1 && writes == 9);
	pp->msi_irq_in_use[0] &= ~1u;
	alloc = 0;
	assert(m.event && stop() == after_event);
	verify();
	assert(!start());
	assert(!stop());
	verify();

	/* Drop each setup and restoration write once. */
	for (int i = 1; i <= 5; i++) {
		reset();
		drop = i;
		assert(start() == -EIO && !errors);
		verify();
	}
	for (int i = 6; i <= 10; i++) {
		reset();
		drop = i;
		assert(!start());
		assert(stop() == -EIO && !attached && !domain);
		verify();
	}
	reset();
	bad_irq = 1;
	assert(start() == -EBUSY && !writes);
	verify();
	reset();
	bad_domain = 1;
	assert(start() == -ENOMEM && !writes);
	verify();
	reset();
	other = 1;
	assert(start() == -EBUSY && !writes);
	verify();
	reset();
	mutate = 1;
	assert(start() == -EBUSY && !writes);
	saved[0x82c / 4] ^= 0x200;
	verify();
	reset();
	np.separate = 1;
	assert(start() == -ENODEV && !writes);
	np.separate = 0;
	verify();
	for (int i = 0; i < 8; i++) {
		reset();
		dbi[(0x828 + i * 12) / 4] = 2;
		assert(start() == -EBUSY && !writes && !domain);
	}
	reset();
	dbi[0x830 / 4] = 1;
	assert(start() == -EBUSY && !writes);
	reset();
	elbi[8 / 4] |= BIT(17);
	assert(start() == -EBUSY && !writes);
	reset();
	elbi[0x18 / 4] |= BIT(17);
	assert(start() == -EBUSY && !writes);
	reset();
	assert(!start());
	dbi[0x820 / 4] = 0x12345000;
	assert(stop() == -EIO && dbi[0x820 / 4] == 0x12345000 &&
	       dbi[0x824 / 4] == 0);
	reset();
	assert(!start() && shiba_wlan_msi_check(&m, &ep) && reads == 4);
	assert(!stop());
	verify();
	reset();
	irqd.hwirq = 470;
	assert(start() == -EINVAL && !writes);
	verify();
	reset();
	irqd.hwirq = 0;
	assert(start() == -EINVAL && !writes);
	verify();
	reset();
	dbi[0x82c / 4] = ~0u;
	saved[0x82c / 4] = ~0u;
	assert(!start() && shiba_wlan_msi_check(&m, &ep));
	assert(!stop());
	verify();
	reset();
	dbi[0x820 / 4] = dbi[0x824 / 4] = dbi[0x82c / 4] = 0;
	memcpy(saved, dbi, sizeof(dbi));
	assert(!start() && shiba_wlan_msi_check(&m, &ep));
	assert(!stop());
	verify();

	/* Reject changed fields and PCI read errors at every config access. */
	for (int i = 1; i <= 4; i++) {
		reset();
		assert(!start());
		drift = i;
		assert(!shiba_wlan_msi_check(&m, &ep));
		assert(!stop());
		verify();
		reset();
		assert(!start());
		bad_config = i;
		assert(!shiba_wlan_msi_check(&m, &ep));
		assert(!stop());
		verify();
	}

	/* Pending IRQs and unexpected enables in any bank must stop handoff. */
	for (int i = 0; i < 8; i++) {
		int pos = (0x830 + i * 12) / 4;
		reset();
		dbi[pos] = 1;
		assert(start() == -EBUSY && !writes && !domain);
		reset();
		assert(!start());
		dbi[pos] = 0x20;
		assert(!shiba_wlan_msi_check(&m, &ep));
		assert(stop() == -EIO && !domain && !attached &&
		       dbi[pos] == 0x20);
		dbi[pos] = 0;
		verify();
		reset();
		assert(!start());
		dbi[pos - 2] ^= 0x20;
		assert(!shiba_wlan_msi_check(&m, &ep));
		dbi[pos - 2] ^= 0x20;
		assert(!stop());
		verify();
	}

#define CHECK_BAD(x)                                    \
	do {                                            \
		reset();                                \
		assert(!start());                       \
		x;                                      \
		assert(!shiba_wlan_msi_check(&m, &ep)); \
		assert(!stop());                        \
		verify();                               \
	} while (0)
	CHECK_BAD(ep.dev.domain = NULL);
	CHECK_BAD(port.dev.domain = NULL);
	CHECK_BAD(root.dev.domain = NULL);
	CHECK_BAD(child.dev.domain = NULL);
	CHECK_BAD(ep.msi_cap = 0);
	CHECK_BAD(port.msi_cap = 0);
	CHECK_BAD(root.bus_flags = 0);
	CHECK_BAD(child.bus_flags = 0);
#undef CHECK_BAD

	reset();
	assert(!start());
	elbi[8 / 4] |= BIT(17);
	assert(handler(77, &m) == IRQ_HANDLED && !dispatch);
	assert(!shiba_wlan_msi_check(&m, &ep));
	assert(stop() == after_event);
	verify();
}

/* Exercise the real host cleanup order around the receiver above.
 * Enumeration is faked at each ownership boundary, including partial failures.
 */
#undef dev_err
#define CONFIG_SHIBA_WLAN_MSI 1
#define CONFIG_PCIEASPM 1
#undef IS_ENABLED
#define IS_ENABLED(x) (x)
#define atomic_t int
#define ATOMIC_INIT(v) (v)
#define dev_err(dev, ...) ++errors
#define dev_info(dev, ...) lifecycle_notice(dev, __VA_ARGS__)
#define to_platform_device(ptr) ((struct platform_device *)(ptr))
#define dev_get_drvdata(dev) ((dev)->drvdata)
struct dev_pm_ops {
	int (*prepare)(struct device *);
};
struct shiba_wlan_link {
	struct device *port, *ufs;
	int stop_error;
	bool attempted;
	struct {
		void *bridge, *elbi;
		u32 retained;
		bool uncertain;
	} regs;
};
struct shiba_host {
	int lock;
	struct shiba_wlan_link link;
	struct shiba_wlan_msi msi;
	struct pci_bus *root, *child;
	bool online, reserved, closing, bridge, atu, selector;
	unsigned int staged, bars, layout, ram_stops;
#ifdef TEST_FREEZER
	unsigned int thawed;
#endif
#ifdef CONFIG_SHIBA_RAM_WLAN_TEST
	unsigned int ram_prepares;
#endif
#ifdef TEST_REPEAT
	unsigned int ram_restarted;
	bool ram_failed;
#else
	bool ram_restarted;
#endif
	unsigned int ram_attempts, ram_passes;
	void *msg_owner;
	bool msg_failed;
#ifdef TEST_CLIENT
	void *client, *client_driver;
	bool draining, quarantined, fault, master_attempted;
#ifdef TEST_RADIO
	bool radio_irq, radio_drained;
#else
	bool attached;
#endif
#endif
};
#ifdef TEST_CLIENT
static bool shiba_client_released;
#endif
static struct {
	int child, parent;
} shiba_aperture;
static int fail_step, locks, live, held, consumed, online_logs, restored_logs;

static int atomic_xchg(int *v, int to)
{
	assert(to == 1);
	return consumed++;
}

static bool pcie_aspm_support_enabled(void)
{
	return fail_step == 1;
}

static void pci_lock_rescan_remove(void)
{
	assert(!locks++);
}

static void pci_unlock_rescan_remove(void)
{
	assert(!--locks);
}

static int release_resource(void *res)
{
	assert(res == &shiba_aperture && held && !live && !domain &&
	       !attached && !locks);
	held = 0;
	return 0;
}

static int shiba_wlan_link_start(struct platform_device *p,
				 struct shiba_wlan_link *l)
{
	assert(p == &pdev && !live && !domain && !attached && !locks);
	assert(!l->attempted && !l->regs.bridge && !l->regs.elbi);
#ifdef TEST_RESTART
	struct shiba_host *h = p->dev.drvdata;

	if (h) {
		assert(!h->layout && h->lock);
		assert(l->regs.retained == (h->ram_restarted ? BIT(10) : 0));
	}
#endif
	l->attempted = true;
	if (fail_step == 2)
		return -EAGAIN;
	l->port = &p->dev;
	l->ufs = &p->dev;
	l->regs.retained = BIT(10);
	l->regs.bridge = dbi;
	l->regs.elbi = elbi;
	live = 1;
	return 0;
}

static int shiba_wlan_link_stop(struct shiba_wlan_link *l)
{
	assert(live && !locks && !domain && !attached);
	assert(l->port == &pdev.dev && l->regs.bridge == dbi &&
	       l->regs.elbi == elbi);
	assert(!memcmp(saved, dbi, sizeof(dbi)) &&
	       !memcmp(orig, elbi, sizeof(elbi)));
	live = 0;
	l->port = l->ufs = NULL;
	return 0;
}

static int shiba_host_enumerate(struct device *dev, struct shiba_host *h)
{
	assert(live && locks && domain && attached && h->msi.armed);
	assert(dev == &pdev.dev && !held);
	if (fail_step == 3)
		return -EBUSY;
	held = 1;
	h->reserved = true;
	if (fail_step == 4)
		return -ENOMEM;
	h->root = &root;
	if (fail_step == 5)
		return -ENOMEM;
	h->online = true;
	if (fail_step == 6)
		ep.dev.domain = NULL;
	if (!shiba_wlan_msi_check(&h->msi, &ep))
		return -EIO;
	return 0;
}

#ifdef TEST_RADIO
static bool release_on_remove;
static unsigned int radio_notices;
#endif

#ifdef TEST_FREEZER
static int system_transition_mutex;
static unsigned int freezer_notices;
static bool pm_freezing, pm_nosig_freezing;
#endif

static int shiba_host_remove_bus(struct shiba_host *h)
{
	assert(h->root == &root && live && locks && domain && attached);
#ifdef TEST_CLIENT
	if (h->client) {
		assert(h->draining && !h->msi.armed);
#ifdef TEST_RADIO
		if (release_on_remove) {
			assert(!shiba_client_released);
			shiba_client_released = true;
		}
#endif
		h->client = h->client_driver = NULL;
	} else
#endif
		assert(h->msi.armed);
	h->root = NULL;
	h->online = false;
	return fail_step == 7 ? -EIO : 0;
}

static void lifecycle_notice(struct device *d, const char *msg, ...)
{
#ifdef TEST_FREEZER
	if (!strcmp(msg, "task freezer cycle=%u thawed host idle\n")) {
		struct shiba_host *h = d->drvdata;
		va_list ap;

		assert(system_transition_mutex && h->lock && !pm_freezing && !pm_nosig_freezing);
		va_start(ap, msg);
		assert(va_arg(ap, unsigned int) == h->ram_stops);
		va_end(ap);
		assert(h->thawed == ++freezer_notices);
		return;
	}
#endif
#ifdef TEST_RADIO
	if (strstr(msg, "radio cycle=")) {
		struct shiba_host *h = d->drvdata;
		va_list ap;

		assert(d == &pdev.dev && !locks && !live && !attached && !domain);
		assert(!strcmp(msg, "radio cycle=%u irq=1 drained=1 restored=1\n"));
		va_start(ap, msg);
		assert(va_arg(ap, unsigned int) == h->ram_stops);
		va_end(ap);
		assert(h->ram_stops && h->ram_passes == h->ram_stops);
		radio_notices++;
		return;
	}
#endif
	assert(d == &pdev.dev && !locks && live);
	if (strstr(msg, "receiver stopped")) {
		assert(!attached && !domain);
		restored_logs++;
	} else if (strstr(msg, "receiver ready")) {
		assert(attached && domain);
		online_logs++;
	}
}

#ifdef TEST_CYCLES
#define SHIBA_PHY_ISOLATED 0xc0
#define sysfs_streq(a, b) (!strcmp(a, b))
#define sysfs_emit(buf, fmt, value) snprintf(buf, 16, fmt, value)
struct device_attribute;
static struct shiba_root_image {
	void *owner;
	struct pci_bus *bus;
	bool removed, stopping;
} shiba_root, shiba_ep;
static struct shiba_config_state { unsigned int depth, undos; } shiba_config;
static void *shiba_live_io;
static int pmu_error;
static u32 pmu = 0x4c0;

#ifdef CONFIG_SHIBA_RAM_WLAN_RESTART
static unsigned int wakes;
static void *owner;
#ifdef CONFIG_SHIBA_RAM_WLAN_INTERLEAVE
static unsigned int attempts;
static bool armed;
static enum { PM_SUSPEND_ON, PM_SUSPEND_TO_IDLE } pm_suspend_target_state;
static bool shiba_ram_s2idle_active(void);
#endif
#include "wakes.h"
#endif

#ifdef CONFIG_SHIBA_RAM_WLAN_TEST
#define pr_info(fmt, value) assert((value) == ++prepares)
static bool in_suspend;
static unsigned int prepares;

static bool shiba_ram_s2idle_active(void)
{
	return in_suspend;
}
#endif

static int shiba_wlan_check(struct platform_device *p, u32 *word)
{
	assert(p == &pdev && !live && !domain && !attached);
	samples++;
	*word = pmu;
	return pmu_error;
}
#endif

#ifdef TEST_FREEZER
static enum { SYSTEM_RUNNING, SYSTEM_RESTART } system_state = SYSTEM_RUNNING;
static enum {
	NO_FAILURE, REBOOTING, USERS_BUSY, THREADS_BUSY, BAD_TIMEOUT,
	USERS_FAIL, THREADS_FAIL,
#ifdef TEST_UFS_FREEZE
	UFS_BUSY,
#endif
	IDLE_LOST,
} freeze_failure;
static bool admin = true;
static unsigned int freeze_timeout_msecs = 2000;
static unsigned int users, threads, sleeps, thaws;
#define CAP_SYS_ADMIN 21
#define capable(cap) ((cap) == CAP_SYS_ADMIN && admin)
#define mutex_lock(m) ((void)lock(m))
#define mutex_trylock(m) (!*(m) && lock(m))

static void mutex_unlock(int *mutex)
{
	unlock(&mutex);
}

static void check_freezing(void);

static int freeze_processes(void)
{
	check_freezing();
	assert(!pm_freezing && !pm_nosig_freezing);
	users++;
	/* A failed user freeze unwinds itself. */
	if (freeze_failure == USERS_FAIL)
		return -EBUSY;
	pm_freezing = true;
	return 0;
}

static int freeze_kernel_threads(void)
{
	check_freezing();
	assert(pm_freezing && !pm_nosig_freezing);
	threads++;
	/* The caller must still thaw userspace after this failure. */
	if (freeze_failure == THREADS_FAIL)
		return -EBUSY;
	pm_nosig_freezing = true;
	return 0;
}

static void msleep(unsigned int ms)
{
	check_freezing();
	assert(pm_freezing && pm_nosig_freezing);
#if defined(TEST_UFS_FREEZE) || defined(CONFIG_SHIBA_RAM_WLAN_COMPARE)
	assert(ms == 6000);
#else
	assert(ms == 1000);
#endif
	sleeps++;
}

#ifdef TEST_UFS_FREEZE
static int shiba_ufs_check_freeze(void)
{
	/* Both freezer stages succeeded, but storage was busy during the hold. */
	msleep(6000);
	return freeze_failure == UFS_BUSY ? -EBUSY : 0;
}
#endif

static void thaw_processes(void)
{
	check_freezing();
	assert(pm_freezing && pm_nosig_freezing == (freeze_failure != THREADS_FAIL));
	pm_freezing = pm_nosig_freezing = false;
	thaws++;
	if (freeze_failure == IDLE_LOST)
		pmu_error = -EIO;
}
#endif

#include "host-lifetime.h"

static unsigned int cases;

static void check_prepare(struct shiba_host *h, int expected)
{
#if defined(CONFIG_SHIBA_WLAN_CLIENT) || defined(CONFIG_SHIBA_RAM_WLAN_TEST)
	struct device dev = { .drvdata = h };
	unsigned int before_locks = acquisitions;
	unsigned int before_samples = samples;
	int before = writes;

	assert(registration.pm && registration.pm->prepare(&dev) == expected);
	assert(acquisitions == before_locks + 1 && !h->lock);
	assert(writes == before && samples == before_samples);
#else
	assert(!registration.pm);
#endif
}

static void lifecycle_case(int step, int lose, bool busy)
{
#ifdef CONFIG_SHIBA_RAM_WLAN_TEST
	/* Only a verified stop via sysfs can admit suspend. */
	const int idle = -EBUSY;
#else
	const int idle = 0;
#endif
	struct shiba_host h = {};
	reset();
	fail_step = step;
	consumed = online_logs = restored_logs = 0;
	drop = lose;
	check_prepare(&h, idle);
	int ret = shiba_host_start(&pdev.dev, &h);
	if ((step && step <= 6) || (lose && lose <= 5)) {
		assert(ret < 0 && !online_logs && !shiba_host_active(&h));
#ifdef TEST_REPEAT
		assert(h.ram_failed == (step != 1));
#endif
	} else {
		assert(!ret && h.online && shiba_host_active(&h) &&
		       online_logs == 1);
		check_prepare(&h, -EBUSY);
		assert(shiba_host_start(&pdev.dev, &h) == -EALREADY);
		if (busy) {
			alloc = 1;
			assert(shiba_host_stop(&h) == -EBUSY && !h.root &&
			       !h.online);
			assert(live && held && domain && attached &&
			       shiba_host_active(&h));
			/* PCI removal alone cannot release the suspend veto. */
			check_prepare(&h, -EBUSY);
			alloc = 0;
		}
		ret = shiba_host_stop(&h);
		assert(ret == ((step == 7 || lose) ? -EIO : 0));
		assert(restored_logs == !lose);
	}
	assert(!live && !locks && !held && !domain && !attached && !h.reserved);
	assert(!shiba_host_active(&h) && !errors);
	check_prepare(&h, idle);
	cases++;
}

#ifdef TEST_CYCLES
#ifdef TEST_FREEZER
#define FREEZE(cmd) freezer_test_store(&pdev.dev, NULL, cmd, sizeof(cmd) - 1)

static void check_freezing(void)
{
	struct shiba_host *h = pdev.dev.drvdata;
	int before = writes;

	assert(system_transition_mutex && !h->lock && h->thawed == h->ram_restarted);
	assert(!live && !domain && !held && !attached && !locks);
	/* A second test and retraining must both stay blocked until thaw. */
	assert(FREEZE("freeze\n") == -EBUSY);
	assert(link_store(&pdev.dev, NULL, "restart", 7) == -EBUSY);
	assert(system_transition_mutex && !h->lock && writes == before);
}

static void freezer_case(struct shiba_host *h)
{
	struct shiba_host ready = *h;
	unsigned int completed = h->ram_restarted;
	int before = writes;

	users = threads = sleeps = thaws = 0;
	assert(link_store(&pdev.dev, NULL, "restart", 7) == -EBUSY);
	assert(h->thawed == completed && !h->lock && writes == before);
	assert(FREEZE("freeze") == -EINVAL);
	assert(FREEZE("freeze\0") == -EINVAL);
	assert(FREEZE("freeze\n\n") == -EINVAL);
	admin = false;
	assert(FREEZE("freeze\n") == -EPERM);
	admin = true;
	other = 1;
	assert(FREEZE("freeze\n") == -EBUSY);
	other = 0;
	pmu_error = -EAGAIN;
	assert(FREEZE("freeze\n") == -EBUSY);
	pmu_error = 0;
	pmu ^= BIT(10);
	assert(FREEZE("freeze\n") == -EBUSY);
	pmu ^= BIT(10);
	assert(!users && !system_transition_mutex && !h->ram_failed);

	/* Each injected failure starts from the same clean hardware stop.
	 * Once an actual attempt fails, further freezes and restarts fail closed.
	 */
	for (int i = REBOOTING; i <= IDLE_LOST; i++) {
		freeze_failure = i;
		system_state = i == REBOOTING ? SYSTEM_RESTART : SYSTEM_RUNNING;
		pm_freezing = i == USERS_BUSY;
		pm_nosig_freezing = i == THREADS_BUSY;
		freeze_timeout_msecs = i == BAD_TIMEOUT ? 20000 : 2000;
		assert(FREEZE("freeze\n") == (i == IDLE_LOST ? -EIO : -EBUSY));
		assert(!system_transition_mutex && !h->lock && h->ram_failed);
		assert(h->thawed == completed && freezer_notices == completed);
		assert(pm_freezing == (i == USERS_BUSY) && pm_nosig_freezing == (i == THREADS_BUSY));
		system_state = SYSTEM_RUNNING;
		pm_freezing = pm_nosig_freezing = false;
		freeze_timeout_msecs = 2000;
		freeze_failure = NO_FAILURE;
		pmu_error = 0;
		assert(FREEZE("freeze\n") == -EBUSY);
		assert(link_store(&pdev.dev, NULL, "restart", 7) == -EBUSY);
		assert(!system_transition_mutex && !h->lock && h->ram_failed);
		assert(h->ram_restarted == completed && writes == before);
		assert(users == (i >= USERS_FAIL) && threads == (i >= THREADS_FAIL));
		assert(sleeps == (i > THREADS_FAIL) && thaws == threads);
		users = threads = sleeps = thaws = 0;
		*h = ready;
	}
	assert(FREEZE("freeze\n") == 7);
	assert(FREEZE("freeze\n") == -EBUSY);
	assert(!system_transition_mutex && !h->lock && !h->ram_failed);
	assert(!pm_freezing && !pm_nosig_freezing && writes == before);
	assert(users == 1 && threads == 1 && sleeps == 1 && thaws == 1);
	assert(h->thawed == completed + 1 && freezer_notices == h->thawed);
}
#endif

/* An incomplete stop blocks the next action. On a handheld boot this is
 * another start, with neither a simulated prepare pass nor a timer wake.
 */
static void check_incomplete(struct shiba_host *h)
{
#if defined(CONFIG_SHIBA_WLAN_AWAKE_TEST) || defined(CONFIG_SHIBA_RAM_WLAN_COMPARE)
	unsigned int used = h->ram_restarted;
	int before = writes;

#ifdef TEST_FREEZER
	unsigned int calls = users;

	assert(FREEZE("freeze\n") == -EBUSY);
	assert(!system_transition_mutex && users == calls && !h->lock);
#endif
	assert(link_store(&pdev.dev, NULL, "restart", 7) < 0);
	assert(h->ram_restarted == used && writes == before && !h->lock);
#else
	check_prepare(h, -EBUSY);
#endif
}

#if defined(CONFIG_SHIBA_RAM_WLAN_RESOURCES) || defined(TEST_CLIENT)
/* The DMA and client models exercise the client callbacks. Here exercise
 * stop, suspend and restart with the resulting host state. For the live
 * client, deliver an interrupt through the real receiver on each pass.
 */
static void complete_pass(struct shiba_host *h)
{
	assert(h->ram_attempts == h->ram_stops && h->ram_passes == h->ram_stops);
#ifdef TEST_CLIENT
	assert(!h->draining && !shiba_client_released);
	assert(!h->client && !h->client_driver && h->msi.armed);
	h->client = h->client_driver = &ep;
#ifdef TEST_RADIO
	struct dw_pcie_rp *pp = &h->msi.pci.pp;
	int before = dispatch;

	assert(!h->radio_irq && !h->radio_drained && !h->master_attempted && !h->msi.event);
	alloc = 1;
	pp->msi_irq_in_use[0] |= 1;
	pp->irq_mask[0] &= ~1u;
	dbi[0x82c / 4] &= ~1u;
	h->master_attempted = true;
	elbi[8 / 4] |= BIT(17);
	dbi[0x830 / 4] |= 1;
	assert(handler(77, &h->msi) == IRQ_HANDLED && dispatch == before + 1);
	assert(h->msi.event && !dbi[0x830 / 4]);
	h->radio_irq = true;
	h->radio_drained = true;
	pp->irq_mask[0] |= 1;
	dbi[0x82c / 4] |= 1;
#else
	assert(!h->attached);
	h->attached = true;
#endif
	h->draining = true;
	assert(!shiba_wlan_msi_gate(&h->msi));
#ifdef TEST_RADIO
	pp->msi_irq_in_use[0] &= ~1u;
	alloc = 0;
#endif
	shiba_client_released = true;
#endif
	h->ram_attempts++;
	h->ram_passes++;
}
#endif

#ifdef TEST_RADIO
/* Simulate .remove reporting success only inside PCI teardown. The
 * explicit DHD release must already be complete when stop begins.
 */
static void check_late_release(struct shiba_host *h)
{
	unsigned int stops = h->ram_stops;
	char buf[16];

	complete_pass(h);
	shiba_client_released = false;
	release_on_remove = true;
	assert(link_store(&pdev.dev, NULL, "stop", 4) == -EBUSY);
	assert(shiba_client_released && h->ram_stops == stops && radio_notices == stops);
#ifdef TEST_REPEAT
	assert(h->ram_failed);
#endif
	assert(!live && !held && !domain && !attached);
	assert(ram_idle_show(&pdev.dev, NULL, buf) == -EIO);
	assert(link_store(&pdev.dev, NULL, "restart", 7) < 0);
	check_incomplete(h);
	release_on_remove = false;
}
#endif

#define LINK(op) link_store(&pdev.dev, NULL, op, sizeof(op) - 1)
#define IDLE() ram_idle_show(&pdev.dev, NULL, buf)
#ifdef TEST_RESTART
static void restart_case(struct shiba_host *h)
{
	unsigned int stops = h->ram_stops;
	char buf[16], expected[16];
	int before = writes;

#define DENY(field, value) do { \
	__typeof__(field) old = (field); \
	(field) = (value); \
	unsigned int used = h->ram_restarted; \
	assert(LINK("restart") < 0 && h->ram_restarted == used); \
	assert(!live && !domain && !attached && writes == before && !h->lock); \
	(field) = old; \
} while (0)
	DENY(h->ram_restarted, h->ram_restarted ^ 1);
	DENY(h->ram_stops, 0);
	DENY(h->ram_stops, stops + 1);
#ifdef TEST_FREEZER
	DENY(h->thawed, stops - 1);
	DENY(h->thawed, stops + 1);
#endif
#ifdef CONFIG_SHIBA_RAM_WLAN_INTERLEAVE
	DENY(h->ram_prepares, prepares - 1);
	DENY(h->ram_prepares, prepares + 1);
	DENY(wakes, wakes - 1);
	DENY(wakes, wakes + 1);
	DENY(attempts, attempts + 1);
	DENY(armed, true);
	DENY(owner, h);
	DENY(pm_suspend_target_state, PM_SUSPEND_TO_IDLE);
#elif defined(CONFIG_SHIBA_RAM_WLAN_RESTART)
	DENY(h->ram_prepares, 4);
	DENY(h->ram_prepares, 6);
	DENY(wakes, 2);
	DENY(wakes, 4);
	DENY(owner, h);
#endif
	DENY(fail_step, 1);
	DENY(h->link.stop_error, -EIO);
	DENY(h->reserved, true);
	DENY(other, 1);
	DENY(pmu_error, -EIO);
	DENY(pmu, SHIBA_PHY_ISOLATED);
	DENY(pmu, 0x4c1);
#if defined(CONFIG_SHIBA_RAM_WLAN_RESOURCES) || defined(TEST_CLIENT)
	DENY(h->ram_attempts, stops + 1);
	DENY(h->ram_passes, stops - 1);
#ifdef TEST_CLIENT
	DENY(h->client, &ep);
	DENY(h->fault, true);
#ifdef TEST_RADIO
	DENY(h->master_attempted, false);
	DENY(h->radio_irq, false);
	DENY(h->radio_drained, false);
	DENY(h->msi.event, false);
#else
	DENY(h->attached, false);
#endif
	DENY(shiba_client_released, false);
#else
	DENY(h->msg_owner, h);
	DENY(h->msg_failed, true);
#endif
#endif
#ifdef TEST_REPEAT
	DENY(h->ram_failed, true);
#endif
#undef DENY
	/* Restore a known idle snapshot after each independent negative test.
	 * Once retraining begins, failure consumes all remaining attempts.
	 */
	struct shiba_host ready = *h;
#ifdef TEST_RADIO
	assert(LINK("restart") == 7);
	check_late_release(h);
	*h = ready;
#endif
	for (int step = 2; step <= 5; step++) {
		fail_step = step;
		assert(LINK("restart") < 0 && h->ram_restarted == stops);
#ifdef TEST_REPEAT
		assert(h->ram_failed && IDLE() == -EIO && h->ram_stops == stops);
#endif
		assert(!live && !held && !locks && !domain && !attached);
		assert(LINK("restart") < 0 && !live && h->ram_restarted == stops);
		*h = ready;
#ifdef TEST_CLIENT
		shiba_client_released = true;
#endif
	}
#if defined(CONFIG_SHIBA_RAM_WLAN_RESOURCES) || defined(TEST_CLIENT)
	/* A stale pass must never certify the next enumeration. */
	enum { SKIPPED, FAILED, REMOVE_ERROR, LIVE_MAPPING };
	for (int failure = SKIPPED; failure <= LIVE_MAPPING; failure++) {
		fail_step = 0;
		assert(LINK("restart") == 7 && h->ram_attempts == stops && h->ram_passes == stops);
		if (failure == FAILED)
			h->ram_attempts++;
		if (failure == REMOVE_ERROR) {
			complete_pass(h);
			fail_step = 7;
		}
		if (failure == LIVE_MAPPING) {
			/* The parent domain must survive a live child mapping,
			 * even if the preflight otherwise completed.
			 */
			complete_pass(h);
			alloc = 1;
			assert(LINK("stop") == -EBUSY && h->ram_stops == stops);
			assert(!h->root && live && held && domain && attached);
			assert(IDLE() == -EIO);
			check_prepare(h, -EBUSY);
			alloc = 0;
#ifdef TEST_REPEAT
			assert(LINK("stop") == -EBUSY);
#else
			assert(LINK("stop") == 4 && h->ram_stops == stops + 1);
#endif
		} else {
			int err = failure == REMOVE_ERROR ? -EIO : -EBUSY;

			assert(LINK("stop") == err);
			assert(h->ram_stops == stops && IDLE() == -EIO);
		}
		assert(!live && !held && !domain && !attached);
#ifdef TEST_REPEAT
		assert(h->ram_failed && h->ram_stops == stops && IDLE() == -EIO);
		assert(LINK("restart") < 0 && h->ram_restarted == stops);
		assert(radio_notices == stops && !live && !held && !domain && !attached);
#endif
		*h = ready;
#ifdef TEST_CLIENT
		shiba_client_released = true;
#endif
	}
#endif
	fail_step = 0;
	shiba_root.stopping = shiba_ep.removed = true;
	shiba_config.undos = 2;
	h->layout = 1;
	assert(LINK("restart") == 7 && h->ram_restarted == stops && live && domain && attached);
#ifdef TEST_RADIO
	unsigned int notices_before = radio_notices;
#endif
	assert(!shiba_root.stopping && !shiba_ep.removed && !shiba_config.undos);
	assert(IDLE() == -EIO && LINK("start") == -EALREADY && LINK("restart") < 0);
#if defined(CONFIG_SHIBA_RAM_WLAN_RESOURCES) || defined(TEST_CLIENT)
	complete_pass(h);
#endif
	assert(LINK("stop") == 4 && h->ram_stops == stops + 1 && !live && !domain && !attached);
	assert(snprintf(expected, sizeof(expected), "%u\n", stops + 1) == 2);
	assert(IDLE() == 2 && !strcmp(buf, expected) && !h->lock);
#ifdef CONFIG_SHIBA_WLAN_AWAKE_TEST
	assert(!h->ram_failed);
	check_prepare(h, 0);
#elif defined(CONFIG_SHIBA_RAM_WLAN_COMPARE)
	assert(!h->ram_failed && !h->ram_prepares && !prepares && !wakes);
	check_prepare(h, -EBUSY);
#elif defined(CONFIG_SHIBA_RAM_WLAN_INTERLEAVE)
	assert(!h->ram_failed && h->ram_prepares == 2 + wakes && prepares == h->ram_prepares);
	check_prepare(h, -EBUSY);
#elif defined(CONFIG_SHIBA_RAM_WLAN_REPEAT)
	assert(!h->ram_failed && h->ram_prepares == 5 && prepares == 5);
	in_suspend = true;
	check_prepare(h, -EBUSY);
	in_suspend = false;
#endif
#ifdef TEST_RADIO
	assert(radio_notices == notices_before + 1);
#endif
}
#endif

static void cycle_cases(void)
{
	struct shiba_host h = {};
	char buf[16];

	reset();
	fail_step = consumed = 0;
	pdev.dev.drvdata = &h;
#ifdef CONFIG_SHIBA_RAM_WLAN_TEST
	in_suspend = true;
#endif
	check_incomplete(&h);
	assert(IDLE() == -EIO && LINK("stop") == -EINVAL);
#if defined(CONFIG_SHIBA_RAM_WLAN_RESOURCES) || defined(TEST_CLIENT)
	/* Missing and failed probes permit teardown but give no pass. */
	for (unsigned int attempted = 0; attempted <= 1; attempted++) {
		assert(LINK("start") == 5);
		h.ram_attempts = attempted;
		assert(LINK("stop") == -EBUSY && !h.ram_stops);
#ifdef TEST_REPEAT
		assert(h.ram_failed);
#endif
		assert(!live && !held && !domain && !attached && IDLE() == -EIO);
		check_incomplete(&h);
		h = (struct shiba_host){};
		consumed = 0;
	}
#endif
#ifdef TEST_RADIO
	assert(LINK("start") == 5);
	check_late_release(&h);
	shiba_client_released = false;
	h = (struct shiba_host){};
	consumed = 0;
#endif
	assert(LINK("start") == 5 && IDLE() == -EIO);
	check_prepare(&h, -EBUSY);
#ifdef TEST_FREEZER
	check_incomplete(&h);
#endif
#if defined(CONFIG_SHIBA_RAM_WLAN_RESOURCES) || defined(TEST_CLIENT)
	complete_pass(&h);
#endif
	assert(LINK("stop") == 4 && h.ram_stops == 1);
#ifdef TEST_RADIO
	assert(radio_notices == 1);
#endif
	assert(IDLE() == 2 && !strcmp(buf, "1\n"));
	assert(LINK("stop") == -EINVAL && LINK("start") == -EALREADY);
#ifdef CONFIG_SHIBA_RAM_WLAN_TEST
#ifdef CONFIG_SHIBA_RAM_WLAN_RESTART
	assert(LINK("restart") < 0 && !h.ram_restarted);
#else
	assert(LINK("restart") == -EINVAL);
#endif
	in_suspend = false;
	check_prepare(&h, -EBUSY);
	in_suspend = true;
	h.ram_stops = 2;
	check_prepare(&h, -EBUSY);
	h.ram_stops = 1;
#endif

	/* A single stale resource must disqualify both checks. */
#define BUSY(field, value) do { \
	__typeof__(field) old = (field); \
	(field) = (value); \
	assert(IDLE() == -EIO); \
	check_incomplete(&h); \
	(field) = old; \
} while (0)
#ifdef CONFIG_SHIBA_RAM_WLAN_COMPARE
	BUSY(h.ram_prepares, 1);
	BUSY(wakes, 1);
	BUSY(owner, &h);
#endif
	BUSY(h.closing, true);
	BUSY(h.online, true);
	BUSY(h.msi.pci.pp.irq_domain, &domain);
	BUSY(h.root, &root);
	BUSY(h.child, &child);
	BUSY(h.reserved, true);
	BUSY(h.bridge, true);
	BUSY(h.atu, true);
	BUSY(h.selector, true);
	BUSY(h.staged, 1);
	BUSY(h.bars, 1);
	BUSY(h.link.port, &pdev.dev);
	BUSY(h.link.ufs, &pdev.dev);
	BUSY(h.link.stop_error, -EIO);
	BUSY(h.link.attempted, false);
	BUSY(h.link.regs.retained, 0);
	BUSY(h.link.regs.uncertain, true);
	BUSY(shiba_live_io, &h);
	BUSY(shiba_root.owner, &h);
	BUSY(shiba_root.bus, &root);
	BUSY(shiba_ep.bus, &child);
	BUSY(shiba_config.depth, 1);
	BUSY(shiba_aperture.parent, 1);
	BUSY(shiba_aperture.child, 1);
#if defined(CONFIG_SHIBA_RAM_WLAN_RESOURCES) || defined(TEST_CLIENT)
	BUSY(h.ram_attempts, 0);
	BUSY(h.ram_passes, 0);
	BUSY(h.ram_restarted, true);
#ifdef TEST_CLIENT
	BUSY(h.client, &ep);
	BUSY(h.client_driver, &ep);
#ifdef TEST_RADIO
	BUSY(h.master_attempted, false);
	BUSY(h.radio_irq, false);
	BUSY(h.radio_drained, false);
	BUSY(h.msi.event, false);
#else
	BUSY(h.attached, false);
	BUSY(h.master_attempted, true);
	BUSY(h.msi.event, true);
#endif
	BUSY(h.draining, false);
	BUSY(h.quarantined, true);
	BUSY(h.fault, true);
	BUSY(h.msi.armed, true);
	BUSY(shiba_client_released, false);
#else
	BUSY(h.msg_owner, &h);
	BUSY(h.msg_failed, true);
#endif
#endif
#undef BUSY
	other = 1;
	assert(IDLE() == -EIO);
	other = 0;
	pmu_error = -EAGAIN;
	assert(IDLE() == -EIO);
	pmu_error = 0;
	for (int bit = 0; bit < 32; bit++) {
		pmu ^= BIT(bit);
		assert(IDLE() == -EIO);
		pmu ^= BIT(bit);
	}
#ifdef CONFIG_SHIBA_RAM_WLAN_COMPARE
	in_suspend = false;
	check_prepare(&h, -EBUSY);
	assert(!prepares && !h.ram_prepares && !wakes);
#elif defined(CONFIG_SHIBA_RAM_WLAN_INTERLEAVE)
	/* The freezer control never reaches device prepare. */
	check_prepare(&h, 0);
	check_prepare(&h, 0);
	assert(h.ram_prepares == 2 && !wakes);
#elif defined(CONFIG_SHIBA_RAM_WLAN_TEST)
	assert(!prepares && !h.ram_prepares);
	for (int i = 0; i < 5; i++)
		check_prepare(&h, 0);
	check_prepare(&h, -EBUSY);
	assert(prepares == 5 && h.ram_prepares == 5 && h.ram_stops == 1);
#endif
	assert(IDLE() == 2 && !strcmp(buf, "1\n") && !h.lock);
#ifdef CONFIG_SHIBA_RAM_WLAN_RESTART
	in_suspend = false;
	assert(LINK("restart") < 0 && !h.ram_restarted);
#if !defined(CONFIG_SHIBA_RAM_WLAN_COMPARE) && !defined(CONFIG_SHIBA_RAM_WLAN_INTERLEAVE)
	wakes = 3;
#endif
#endif
#ifdef TEST_RESTART
#ifdef TEST_REPEAT
	for (unsigned int i = 1; i < 8; i++) {
		assert(h.ram_stops == i && h.ram_restarted == i - 1);
#ifdef CONFIG_SHIBA_RAM_WLAN_INTERLEAVE
		if (i <= MAX_ATTEMPTS) {
			assert(LINK("restart") < 0);
			in_suspend = true;
			armed = true;
			check_prepare(&h, -EBUSY);
			armed = false;
			attempts++;
			check_prepare(&h, -EBUSY);
			attempts--;
			check_prepare(&h, 0);
			assert(h.ram_prepares == 2 + i);
			in_suspend = false;
			attempts++;
			assert(LINK("restart") < 0);
			wakes++;
			/* A timer alone cannot authorize another prepare. */
			in_suspend = true;
			check_prepare(&h, -EBUSY);
			in_suspend = false;
		}
#endif
#ifdef TEST_FREEZER
		freezer_case(&h);
#endif
		restart_case(&h);
	}
	assert(h.ram_stops == 8 && radio_notices == 8 && h.ram_restarted == 7);
	int before = writes;

	assert(LINK("restart") == -EBUSY && writes == before && !h.ram_failed);
#ifdef TEST_FREEZER
	check_incomplete(&h);
	assert(h.thawed == 7 && freezer_notices == 7 && !h.ram_failed);
#endif
	assert(IDLE() == 2 && !strcmp(buf, "8\n") && !live && !domain && !attached);
#else
	restart_case(&h);
#endif
	assert(LINK("restart") < 0 && LINK("start") == -EALREADY);
#else
	assert(LINK("restart") == -EINVAL);
#endif

	/* Hardware teardown may finish despite a failed or incomplete PCI cleanup. */
	for (int partial = 0; partial < 2; partial++) {
		reset();
		h = (struct shiba_host){};
		consumed = 0;
		fail_step = partial ? 0 : 7;
		assert(LINK("start") == 5);
		h.bars = partial;
		assert(LINK("stop") == (partial ? -EBUSY : -EIO));
		assert(!h.ram_stops && IDLE() == -EIO);
		check_incomplete(&h);
	}
#undef IDLE
#undef LINK
	pdev.dev.drvdata = NULL;
}
#endif

int main(void)
{
	struct shiba_host online_only = { .online = true };

	check_prepare(&online_only, -EBUSY);
	receiver_cases();
	puts("MSI receiver and domain checks passed.");
	for (int step = 0; step <= 7; step++)
		lifecycle_case(step, 0, false);
	for (int lose = 1; lose <= 10; lose++)
		lifecycle_case(0, lose, false);
	lifecycle_case(0, 0, true);
#ifdef TEST_CYCLES
	cycle_cases();
#ifdef TEST_FREEZER
#ifdef TEST_UFS_FREEZE
	puts("UFS activity during the hold forced a thaw and blocked retry and retrain.");
#endif
	puts("Seven task freezer cycles passed, including balanced error unwinds and failed restart guards.");
#elif defined(CONFIG_SHIBA_WLAN_AWAKE_TEST)
	puts("Awake station passed eight stops without suspend, rejected stale state and a ninth start.");
#elif defined(CONFIG_SHIBA_RAM_WLAN_INTERLEAVE)
	puts("Interleaved RAM station required fresh stops and timer wakes and rejected a ninth start.");
#elif defined(CONFIG_SHIBA_RAM_WLAN_REPEAT)
	puts("RAM station passed eight stops and rejected a ninth start, stale claims and retries after failure.");
#elif defined(CONFIG_SHIBA_RAM_WLAN_RADIO)
	puts("RAM radio host required fresh MSI, IRQ and DMA drain on both stops, vetoed stale state.");
#elif defined(CONFIG_SHIBA_RAM_WLAN_ATTACH)
	puts("RAM host required fresh client release on both stops and rejected stale state.");
#elif defined(CONFIG_SHIBA_RAM_WLAN_RESOURCES)
	puts("RAM host required a successful preflight for each stop and denied stale results.");
#elif defined(CONFIG_SHIBA_RAM_WLAN_RESTART)
	puts("RAM host restart required five prepares, timer wakes and a clean idle host.");
#else
	puts("RAM host accepted five prepares after a clean stop. Idle and suspend guards passed.");
#endif
#elif defined(CONFIG_SHIBA_WLAN_CLIENT)
	printf("MSI client lifecycle and suspend guard passed %u scenarios.\n", cases);
#else
	printf("MSI host lifecycle passed %u scenarios.\n", cases);
#endif
	return 0;
}
