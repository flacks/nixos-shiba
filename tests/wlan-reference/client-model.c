/* SPDX-License-Identifier: GPL-2.0-only */
/* Compile the production policy with a little-endian PCI register file. */
#include <assert.h>
#include <endian.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <linux/pci_regs.h>
#include "radio-model.h"

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
/* Match the kernel's single-argument static_assert under GNU C11. */
#undef static_assert
#define static_assert(expr) _Static_assert(expr, #expr)
#define __iomem
#define PCIBIOS_SUCCESSFUL 0
#define PCIBIOS_SET_FAILED 0x88
#define PCIBIOS_DEVICE_NOT_FOUND 0x86
#define BIT(b) (1ul << (b))
#define test_bit(b, p) ((*(p)) & BIT(b))
#define DMA_BIT_MASK(b) ((1ull << (b)) - 1)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, y) ((x) = (y))
#define smp_load_acquire(p) (*(p))
#define SZ_4M (1ul << 22)
#define SZ_1M (1ul << 20)
#define SHIBA_MSI_VECTOR 1u
#define MSI_ADDRESS 0x60ffe000
#define SHIBA_SPROM_RESET 0x80080
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define U32_MAX UINT32_MAX
#define PCIE_MSI_ADDR_LO 0x820
#define PCIE_MSI_ADDR_HI 0x824
#define IS_ENABLED(x) IS_ENABLED_##x
#ifdef CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT
#define IS_ENABLED_CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT 1
#else
#define IS_ENABLED_CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT 0
#endif
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
#define IS_ENABLED_CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST 1
#else
#define IS_ENABLED_CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST 0
#endif
#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
#define IS_ENABLED_CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST 1
#else
#define IS_ENABLED_CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST 0
#endif
#if defined(CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST) && !defined(CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST)
#define TEST_PCIE_ONLY 1
#else
#define TEST_PCIE_ONLY 0
#endif
#define PCI_BUS_FLAGS_NO_MSI 1
#define PCIE_MSI_INTR0_STATUS 0x830
#define PCIE_MSI_INTR0_ENABLE 0x828
#define PCIE_MSI_INTR0_MASK 0x82c

struct dw_pcie_rp {
	unsigned int irq;
	u64 msi_data;
	unsigned long msi_irq_in_use[1];
	void *irq_domain;
};

struct device {
	u64 coherent_dma_mask;
	u64 *dma_mask;
	void *driver, *of_node, *drvdata;
	struct device *parent;
};

struct pci_bus {
	unsigned int bus_flags;
	struct pci_dev *self;
	void *ops, *sysdata;
};

struct pci_driver {
	const char *name;
};
static struct pci_driver pcieh = { .name = "pcieh" }, other;

struct pci_dev {
	struct pci_bus *bus;
	unsigned int vendor, device, devfn, subsystem_vendor, subsystem_device, class, revision;
	unsigned int irq;
	bool is_busmaster, msi_enabled, enabled;
	struct device dev;
	struct pci_driver *driver;
};

struct shiba_phy_io {
	void *cfg, *bridge, *perst;
};

struct shiba_wlan_msi {
	bool armed, event;
	struct {
		struct dw_pcie_rp pp;
	} pci;
};

struct shiba_host {
	struct {
		struct shiba_phy_io regs;
		struct {
			unsigned int train;
		} trace;
	} link;
	struct pci_bus *root, *child;
	struct shiba_wlan_msi msi;
	struct pci_dev *client;
	struct pci_driver *client_driver;
	bool online, closing, lock;
#ifdef TEST_REPEAT
	bool ram_failed;
	unsigned int ram_restarted;
#else
	bool ram_restarted;
#endif
	unsigned int ram_attempts, ram_passes, ram_stops;
	struct {
		u32 old, last;
		bool dirty;
	} undo[11];
	bool fault, draining, master_attempted, quarantined;
#ifdef TEST_RADIO
	bool radio_irq, radio_drained;
#else
	bool attached;
#endif
};

static u8 dbi[0x900], cfg[4096], initial[4096];
static bool connected;
static unsigned int writes;
static void *dropped;
static struct shiba_host h;
static u64 dma;
static struct pci_dev ep;

static bool shiba_host_connected(struct shiba_phy_io *r)
{
	return connected && r->bridge == dbi && r->cfg == cfg;
}

static u32 readl(void *p)
{
	u32 v;

	memcpy(&v, p, sizeof(v));
	return le32toh(v);
}

static u16 readw(void *p)
{
	u16 v;

	memcpy(&v, p, sizeof(v));
	return le16toh(v);
}

static void writel(u32 v, void *p)
{
	writes++;
	if (p == dropped)
		return;
	if (p == cfg + 0x90)
		v = readl(p) & ~v;
	v = htole32(v);
	memcpy(p, &v, sizeof(v));
}

static void writew(u16 v, void *p)
{
	writes++;
	if (p == dropped)
		return;
	if (p == cfg + 0x4c)
		v = (v & 0x7fff) | ((readw(p) & ~v) & 0x8000);
	v = htole16(v);
	memcpy(p, &v, sizeof(v));
}

#define pr_err(...) ((void)0)
#include "shiba-wlan-runtime.h"

static void accept(bool child, int pos, int size, u32 value)
{
	assert(!shiba_runtime_write(&h, child, pos, size, value));
}

static void reject(bool child, int pos, int size, u32 value)
{
	unsigned int prior = writes;

	assert(shiba_runtime_write(&h, child, pos, size, value));
	assert(prior == writes);
}

static struct pci_dev port;
static struct pci_bus root, child;
static int shiba_host_ops, shiba_root_ops;
static unsigned int attempt, wait, reads, barriers;
static unsigned int sets, checks, logs, holds, transitions;
static unsigned int mapping;
static bool gate_error, irq_synced;
static bool pending, status_err, status_pending;
static bool stuck_gpio, low_error, stop_error;
static int fails;
static int gpio;
static int reported;
#define GPIO_LINE_DIRECTION_OUT 0
#define dev_crit(dev, fmt, idle, drained, reset) \
	do {                                     \
		logs++;                          \
		reported = (reset);              \
	} while (0)
#define dma_rmb() (++barriers)
static bool pci_is_pcie(struct pci_dev *dev)
{
	return dev == &ep;
}
#define pci_pcie_cap(dev) 0xac

static void pci_clear_master(struct pci_dev *d)
{
	u8 *p = (d == &port ? dbi : cfg) + PCI_COMMAND;
	u16 orig = readw(p);

	/* Linux clears its software flag even if the write fails. */
	d->is_busmaster = false;

	assert(h.draining && !h.quarantined);
	if (d == &ep) {
		attempt++;
		if (fails > 0) {
			fails--;
			return;
		}
	} else {
		assert(d == &port && (!h.master_attempted || barriers));
		assert(!(readw(cfg + PCI_COMMAND) & PCI_COMMAND_MASTER));
	}
	if (orig & PCI_COMMAND_MASTER)
		shiba_runtime_write(&h, d == &ep, PCI_COMMAND, 2,
				    orig & ~PCI_COMMAND_MASTER);
}

static int pci_read_config_word(struct pci_dev *d, int pos, u16 *result)
{
	assert(!h.quarantined && (pos == PCI_COMMAND || pos == SHIBA_EP_CTL));
	if (!connected)
		return -EIO;
	*result = readw((d == &port ? dbi : cfg) + pos);
	reads++;
	return 0;
}

#ifdef TEST_ACK_PME
static struct { u32 baseline[64]; } shiba_ep;
static struct {
	unsigned int reads, requests, reports, fail_read;
	bool reassert;
} pme;

static int pci_read_config_dword(struct pci_dev *d, int pos, u32 *result)
{
	assert(d == &ep && pos == SHIBA_EP_PMCSR);
	assert(irq_synced && !mapping && !h.msi.armed && h.radio_drained);
	assert(!ep.enabled && !ep.is_busmaster && !port.enabled && !port.is_busmaster);
	assert(shiba_runtime_owned(&h));
	if (++pme.reads == pme.fail_read || !connected)
		return -EIO;
	*result = readl(cfg + pos);
	return 0;
}

static int pci_write_config_word(struct pci_dev *d, int pos, u16 value)
{
	int ret;

	assert(d == &ep && pos == SHIBA_EP_PMCSR && value == 0xc008);
	assert(pme.reads == 1 && !pme.requests && shiba_runtime_owned(&h));
	pme.requests++;
	ret = shiba_runtime_write(&h, true, pos, 2, value);
	/* A new event can arrive after the callback's own readback. */
	if (!ret && pme.reassert)
		cfg[pos + 1] |= 0x80;
	return ret;
}

static void pr_info(const char *fmt, unsigned int cycle)
{
	assert(!strcmp(fmt, "station endpoint PME acknowledged cycle=%u\n"));
	assert(cycle == h.ram_stops + 1 && pme.reads == 2);
	pme.reports++;
}
#endif

static int pci_wait_for_pending_transaction(struct pci_dev *d)
{
	assert(d == &ep && readw(cfg + PCI_COMMAND) == SHIBA_EP_INTX);
	assert(readw(dbi + PCI_COMMAND) == SHIBA_PORT_ON);
	reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	wait++;
	return !pending;
}

static int pcie_capability_read_word(struct pci_dev *d, int pos, u16 *result)
{
	assert(d == &ep && pos == PCI_EXP_DEVSTA && wait);
	*result = status_pending ? PCI_EXP_DEVSTA_TRPND : 0;
	return status_err ? -EIO : 0;
}

static void pci_bus_set_ops(struct pci_bus *bus, void *ops)
{
	assert(ops == &shiba_root_ops && h.quarantined);
	bus->ops = ops;
}

static int gpiod_set_raw_value_cansleep(void *line, int val)
{
	assert(line == &gpio && val == 0 && h.quarantined);
	assert(child.ops == &shiba_root_ops && root.ops == &shiba_root_ops);
	assert(!transitions);
	sets++;
	return stuck_gpio ? -EIO : 0;
}

static int shiba_wlan_low(void *line, int direction)
{
	assert(line == &gpio && direction == GPIO_LINE_DIRECTION_OUT && sets);
	checks++;
	return low_error && holds ? -EIO : 0;
}

static void usleep_range(int lo, int hi)
{
	assert(lo == 15000 && hi == 17000 && checks && !transitions);
	holds++;
}

static int shiba_train_stop(struct shiba_phy_io *r, unsigned int *train)
{
	assert(r == &h.link.regs && train == &h.link.trace.train);
	assert(holds && checks == 2);
	transitions++;
	return stop_error ? -ETIMEDOUT : 0;
}

#include "shiba-wlan-quiesce.h"

static void init(void)
{
	connected = true;
	dropped = NULL;
	memset(&h, 0, sizeof(h));
	memset(&ep, 0, sizeof(ep));
	memset(&port, 0, sizeof(port));
	attempt = wait = reads = barriers = sets = checks = logs = holds =
		transitions = 0;
	pending = status_err = status_pending = stuck_gpio = low_error =
		stop_error = false;
	reported = fails = mapping = 0;
	gate_error = irq_synced = false;
	root.bus_flags = child.bus_flags = 0;
	h.msi.pci.pp.irq = 1;
	h.root = &root;
	h.child = &child;
	h.link.regs.perst = &gpio;
	ep.bus = &child;
	child.sysdata = &h;
	child.self = &port;
	child.ops = root.ops = &shiba_host_ops;
	memset(dbi, 0, sizeof(dbi));
	memset(cfg, 0, sizeof(cfg));
	dma = DMA_BIT_MASK(36);
	ep.dev.dma_mask = &dma;
	ep.dev.coherent_dma_mask = dma;
	ep.driver = &pcieh;
	h.link.regs.cfg = cfg;
	h.link.regs.bridge = dbi;
	h.msi.armed = true;
	h.msi.pci.pp.irq_domain = &h;
	h.msi.pci.pp.msi_data = MSI_ADDRESS;
	h.client = &ep;
	h.client_driver = ep.driver;
	writel(MSI_ADDRESS, dbi + PCIE_MSI_ADDR_LO);
	writel(SHIBA_MSI_VECTOR, dbi + PCIE_MSI_INTR0_ENABLE);
	writel(SHIBA_MSI_VECTOR, dbi + PCIE_MSI_INTR0_MASK);
	writel(0x00100002, dbi + PCI_COMMAND);
	writel(0x00100002, cfg + PCI_COMMAND);
	writel(0x008a6805, cfg + 0x58);
	writel(0x4008, cfg + SHIBA_EP_PMCSR);
#ifdef TEST_ACK_PME
	memset(&pme, 0, sizeof(pme));
	shiba_ep.baseline[SHIBA_EP_PMCSR / 4] = 0x4108;
#endif
	writel(0x18000000, cfg + 0x80);
	writel(SHIBA_SPROM_RESET, cfg + 0x88);
	memcpy(initial, cfg, sizeof(cfg));
	writes = 0;
}

static int shiba_wlan_msi_gate(struct shiba_wlan_msi *msi)
{
	assert(msi == &h.msi);
	msi->armed = false;
	writel(0, dbi + PCIE_MSI_INTR0_ENABLE);
	return gate_error ? -EIO : 0;
}

static void synchronize_irq(unsigned int irq)
{
	assert(irq == h.msi.pci.pp.irq && !h.msi.armed);
	assert(!readl(dbi + PCIE_MSI_INTR0_ENABLE));
	irq_synced = true;
}

static bool pci_is_enabled(struct pci_dev *dev)
{
	return dev->enabled;
}

static void pci_disable_device(struct pci_dev *dev)
{
	assert(dev == &port && !port.is_busmaster);
	dev->enabled = false;
}

#if defined(CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT) || defined(CONFIG_SHIBA_WLAN_CLIENT)
static bool pci_dev_msi_enabled(struct pci_dev *dev)
{
	return dev->msi_enabled;
}
#endif

#if defined(CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT) || defined(TEST_RADIO)
static unsigned int irq_find_mapping(void *domain, unsigned int hwirq)
{
	assert(domain == &h && !hwirq);
	return mapping;
}
#endif

#ifdef CONFIG_SHIBA_WLAN_CLIENT
/* Exercise the actual claim checks too, including the host lock and PCI
 * driver's reference. The topology itself is tested in the DMA model.
 */
#define SHIBA_DMA_MASK DMA_BIT_MASK(36)
#define smp_store_release(p, v) (*(p) = (v))
#define dev_get_drvdata(dev) ((dev)->drvdata)
static struct { int driver; } shiba_host_driver;
static struct device parent = {
	.driver = &shiba_host_driver.driver, .drvdata = &h, .of_node = &h,
};
static struct { struct device dev; } bridge = { .dev.parent = &parent };
static bool check_error;

#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
static unsigned int accepted;

static void dev_info(struct device *d, const char *msg)
{
	assert(!strcmp(msg, "phosh Wi-Fi client accepted after thaw\n"));
	assert(d == &parent && h.lock && h.client == &ep && h.client_driver == &pcieh);
	assert(!root.bus_flags && !child.bus_flags && !accepted++);
}
#endif

static struct pci_dev *pci_dev_get(struct pci_dev *d)
{
	assert(!TEST_PCIE_ONLY);
	assert(h.lock && !h.client && d == &ep);
	return d;
}

#define pci_find_host_bridge(bus) (&bridge)

static bool mutex_trylock(bool *lock)
{
	assert(!TEST_PCIE_ONLY);
	if (*lock)
		return false;
	*lock = true;
	return true;
}

static void mutex_unlock(bool *lock)
{
	assert(*lock);
	*lock = false;
}

static bool shiba_dma_topology(struct device *dev, void *np)
{
	assert(h.lock);
	return dev == &ep.dev && np == parent.of_node;
}

static int shiba_host_check(struct shiba_host *host, struct pci_dev *dev)
{
	assert(host == &h && dev == &ep && h.lock);
	return check_error ? -EIO : 0;
}
#endif

#include "client-checks.h"

/* PCI enables the port before the endpoint. Program one vector with the
 * ordering used by pci_write_msg_msi() and msi_capability_init().
 */
static void enable_msi(void)
{
	accept(false, PCI_COMMAND, 2, SHIBA_PORT_ON);
	port.enabled = port.is_busmaster = ep.enabled = true;
	accept(true, SHIBA_EP_CTL, 2, SHIBA_EP_OFF);
	h.msi.pci.pp.msi_irq_in_use[0] = 1;
	ep.irq = mapping = 2;
	accept(true, SHIBA_EP_CTL, 2, SHIBA_EP_OFF);
	accept(true, SHIBA_EP_LO, 4, MSI_ADDRESS);
	accept(true, SHIBA_EP_HI, 4, 0);
	accept(true, SHIBA_EP_DATA, 2, 0);
	reject(true, SHIBA_EP_CTL, 2, SHIBA_EP_ON);
	accept(true, PCI_COMMAND, 2, SHIBA_EP_INTX);
	accept(true, SHIBA_EP_CTL, 2, SHIBA_EP_ON);
	assert(readl(cfg + 0x58) == 0x008b6805);
	ep.msi_enabled = true;
	reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	writel(0, dbi + PCIE_MSI_INTR0_MASK);
}

/* Emulate child IRQ and vector release between quiesce and client_end. */
static void release(void)
{
	writel(SHIBA_MSI_VECTOR, dbi + PCIE_MSI_INTR0_MASK);
	shiba_wlan_client_block_irq(&ep);
	assert(irq_synced);
	accept(true, SHIBA_EP_CTL, 2, SHIBA_EP_OFF);
	accept(true, PCI_COMMAND, 2, PCI_COMMAND_MEMORY);
	h.msi.pci.pp.msi_irq_in_use[0] = 0;
	ep.irq = mapping = 0;
	ep.msi_enabled = ep.enabled = false;
	shiba_wlan_client_end(&ep);
	assert(root.bus_flags & PCI_BUS_FLAGS_NO_MSI);
	assert(child.bus_flags & PCI_BUS_FLAGS_NO_MSI);
	assert(!port.enabled && !port.is_busmaster);
	ep.driver = NULL;
	assert(readl(dbi + PCI_COMMAND) == 0x00100002);
}

static void test_guards(void)
{
	unsigned int offset;

	init();
	assert(!shiba_runtime_readable(0x40));
	assert(shiba_runtime_readable(0x88));
	assert(shiba_runtime_readable(SHIBA_EP_LO));
	h.client = NULL;
	reject(false, PCI_COMMAND, 2, SHIBA_PORT_ON);
	h.client = &ep;
	ep.driver = &other;
	reject(true, 0x80, 4, 0x18001000);
	ep.driver = &pcieh;
	connected = false;
	reject(false, PCI_COMMAND, 2, SHIBA_PORT_ON);
	connected = true;
	h.msi.armed = false;
	reject(false, PCI_COMMAND, 2, SHIBA_PORT_ON);
	h.msi.armed = true;
	dma = UINT64_MAX;
	reject(false, PCI_COMMAND, 2, SHIBA_PORT_ON);
	dma = DMA_BIT_MASK(36);

	reject(true, PCI_COMMAND, 2, SHIBA_PORT_ON);
	reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	reject(true, PCI_COMMAND, 2, SHIBA_EP_INTX);
	reject(true, PCI_COMMAND, 4, SHIBA_PORT_ON);
	reject(true, SHIBA_EP_PMCSR, 4, 3);
	reject(true, SHIBA_EP_PMCSR, 4, 0xc108);
	accept(true, SHIBA_EP_PMCSR, 4, 0xc008);
	assert(!writes);
	writel(0x1234c008, cfg + SHIBA_EP_PMCSR);
	accept(true, SHIBA_EP_PMCSR, 4, 0x1234c008);
	assert(readl(cfg + SHIBA_EP_PMCSR) == 0x12344008);

	for (offset = PCI_BASE_ADDRESS_0; offset <= PCI_BASE_ADDRESS_5;
	     offset += 4)
		reject(true, offset, 4, 0x60400000);
	reject(true, 0x88, 4, 0x80480);
	reject(true, 0x88, 4, 0x88480);
	reject(true, 0x80, 4, 0x18000001);
	reject(true, 0x70, 4, 0x19000000);
	reject(true, 0x8c, 4, 0x08000000);
	reject(true, 0x84, 4, 0x200000);
	reject(true, 0xb4, 2, 0xac10);
	reject(true, 0xbc, 4, 0x10110100);
	reject(true, 0xdc, 2, 3);
	reject(true, 0x208, 4, 1);
	reject(true, 0x248, 4, 1);
	reject(true, 0xac, 4, 0x18508000);
	reject(true, SHIBA_EP_CTL, 2, 0x9b);
	reject(true, SHIBA_EP_LO, 4, 0x60500000);
	reject(true, SHIBA_EP_HI, 4, 1);
	reject(true, SHIBA_EP_DATA, 2, 1);
	reject(true, SHIBA_EP_DATA, 4, 0);
	reject(true, SHIBA_EP_CTL, 2, SHIBA_EP_ON);
	reject(true, 0x90, 4, BIT(16));
	cfg[0x92] = 1;
	accept(true, 0x90, 4, BIT(16));
	assert(!readl(cfg + 0x90));

	/* Restore must never overwrite a value the driver did not set. */
	init();
	dropped = cfg + 0x80;
	assert(shiba_runtime_write(&h, true, 0x80, 4, 0x18001000));
	assert(h.fault);
	reject(false, PCI_COMMAND, 2, SHIBA_PORT_ON);
	assert(shiba_runtime_restore(&h) == -EIO);
	assert(!memcmp(cfg, initial, sizeof(cfg)));
	init();
	accept(true, 0x80, 4, 0x18001000);
	writel(0x18003000, cfg + 0x80);
	assert(shiba_runtime_restore(&h) == -EIO);
	assert(readl(cfg + 0x80) == 0x18003000);
}

static void start(void)
{
	init();
#ifdef CONFIG_SHIBA_RAM_WLAN_ATTACH
	h.ram_attempts = 1;
#endif
	enable_msi();
	assert(!h.master_attempted);
	accept(true, 0x70, 4, 0x1853a000);
	accept(true, 0x70, 4, 0x1853b000);
	accept(true, 0x70, 4, 0x1853c000);
	reject(true, 0x70, 4, 0x1853d000);
	reject(true, 0x70, 4, 0x1853b004);
}

#ifdef CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT
/* A failed completion must not report a successful diagnostic, even if the
 * rest of the hardware and software states match the expected profile.
 */
static void test_preflight(void)
{
	unsigned int value;

	start();
	for (value = 0; value <= UINT16_MAX; value++) {
		if (value & PCI_COMMAND_MASTER) {
			reject(true, PCI_COMMAND, 2, value);
			reject(true, PCI_COMMAND, 4, value);
		}
	}
	assert(!h.master_attempted);
	assert(shiba_wlan_client_attached(&ep));
	assert(shiba_wlan_client_quiesce(&ep, true));
	assert(h.draining && !attempt && !wait && !sets && !logs);
	release();
	assert(shiba_wlan_client_released());
	assert(!shiba_runtime_restore(&h));
	assert(!memcmp(cfg, initial, sizeof(cfg)));
}

static void test_attach_failure(void)
{
#define CHECK_ATTACH(fault)                                           \
	do {                                                          \
		start();                                              \
		shiba_client_released = false;                        \
		fault;                                                \
		assert(!shiba_wlan_client_attached(&ep));             \
		assert(!h.attached && !shiba_wlan_client_released()); \
	} while (0)
	CHECK_ATTACH(connected = false);
	CHECK_ATTACH(ep.is_busmaster = true);
	CHECK_ATTACH(ep.msi_enabled = false);
	CHECK_ATTACH(ep.enabled = false);
	CHECK_ATTACH(h.msi.event = true);
	CHECK_ATTACH(h.master_attempted = true);
	CHECK_ATTACH(mapping = 0);
	CHECK_ATTACH(h.msi.armed = false);
	CHECK_ATTACH(writel(SHIBA_MSI_VECTOR, dbi + PCIE_MSI_INTR0_MASK));
	CHECK_ATTACH(writew(SHIBA_EP_RUNNING, cfg + PCI_COMMAND));
	CHECK_ATTACH(writew(SHIBA_EP_OFF, cfg + SHIBA_EP_CTL));
	CHECK_ATTACH(writew(PCI_COMMAND_MEMORY, dbi + PCI_COMMAND));
	CHECK_ATTACH(writel(0, cfg + SHIBA_EP_LO));
	CHECK_ATTACH(h.fault = true);
#undef CHECK_ATTACH
}

static void test_release_failure(void)
{
	start();
	shiba_client_released = false;
	assert(shiba_wlan_client_attached(&ep));
	assert(shiba_wlan_client_quiesce(&ep, true));
	gate_error = true;
	release();
	assert(h.fault && !shiba_wlan_client_released());

	/* Isolate the release checks by changing one field after each
	 * successful teardown and running the verification again.
	 */
#define CHECK_RELEASE(fault)                                  \
	do {                                                  \
		start();                                      \
		assert(shiba_wlan_client_attached(&ep));      \
		assert(shiba_wlan_client_quiesce(&ep, true)); \
		release();                                    \
		assert(shiba_wlan_client_released());         \
		shiba_client_released = false;                \
		h.ram_passes = 0;                             \
		fault;                                        \
		shiba_client_check_release(&h, &ep);          \
		assert(!shiba_wlan_client_released());        \
	} while (0)
	CHECK_RELEASE(connected = false);
	CHECK_RELEASE(ep.is_busmaster = true);
	CHECK_RELEASE(ep.msi_enabled = true);
	CHECK_RELEASE(ep.enabled = true);
	CHECK_RELEASE(port.enabled = true);
	CHECK_RELEASE(port.is_busmaster = true);
	CHECK_RELEASE(port.msi_enabled = true);
	CHECK_RELEASE(h.msi.event = true);
	CHECK_RELEASE(h.master_attempted = true);
	CHECK_RELEASE(mapping = 2);
	CHECK_RELEASE(h.msi.armed = true);
	CHECK_RELEASE(h.msi.pci.pp.msi_irq_in_use[0] = 1);
	CHECK_RELEASE(writel(0, dbi + PCIE_MSI_INTR0_MASK));
	CHECK_RELEASE(writew(SHIBA_EP_RUNNING, cfg + PCI_COMMAND));
	CHECK_RELEASE(writew(SHIBA_EP_ON, cfg + SHIBA_EP_CTL));
	CHECK_RELEASE(writew(SHIBA_PORT_ON, dbi + PCI_COMMAND));
	CHECK_RELEASE(writel(SHIBA_MSI_VECTOR, dbi + PCIE_MSI_INTR0_STATUS));
	CHECK_RELEASE(writel(SHIBA_MSI_VECTOR, dbi + PCIE_MSI_INTR0_ENABLE));
	CHECK_RELEASE(h.fault = true);
	CHECK_RELEASE(h.draining = false);
#ifdef CONFIG_SHIBA_RAM_WLAN_ATTACH
	CHECK_RELEASE(h.ram_attempts = 0);
	CHECK_RELEASE(h.ram_attempts = 2);
	CHECK_RELEASE(h.ram_passes = 1);
	CHECK_RELEASE(h.ram_stops = 1);
#endif
#undef CHECK_RELEASE
}
#endif

#ifdef CONFIG_SHIBA_WLAN_CLIENT
static void prepare_claim(unsigned int cycle)
{
	init();
	check_error = false;
#ifdef TEST_CLIENT
	shiba_client_released = false;
#endif
	h.client = NULL;
	h.client_driver = NULL;
	h.online = true;
	h.ram_attempts = h.ram_passes = h.ram_stops = cycle;
	h.ram_restarted = cycle;
	root.bus_flags = child.bus_flags = PCI_BUS_FLAGS_NO_MSI;
	port.bus = &root;
	ep.vendor = ep.subsystem_vendor = 0x14e4;
	ep.device = 0x4444;
	ep.subsystem_device = 0x4398;
	ep.class = 0x028000;
	ep.revision = 3;
}
#endif

#ifdef TEST_CLIENT
static void claim_msi(unsigned int cycle)
{
	prepare_claim(cycle);
	assert(!shiba_wlan_client_begin(&ep) && !h.lock);
	assert(h.client == &ep && h.client_driver == &pcieh);
	assert(!root.bus_flags && !child.bus_flags);
	assert(h.ram_attempts == cycle + 1 && h.ram_passes == cycle);
	assert(!shiba_wlan_client_released());
	enable_msi();
}

static void test_claim(unsigned int cycle)
{
#define DENY(field, value) do {                                               \
	__typeof__(field) saved = (field);                                    \
	(field) = (value);                                                    \
	assert(shiba_wlan_client_begin(&ep) < 0);                             \
	assert(!h.client && !h.client_driver && !writes);                     \
	assert(root.bus_flags & child.bus_flags & PCI_BUS_FLAGS_NO_MSI);      \
	(field) = saved;                                                      \
} while (0)
	prepare_claim(cycle);
	DENY(h.lock, true);
	DENY(h.closing, true);
#ifdef TEST_RADIO
	DENY(h.master_attempted, true);
	DENY(h.radio_irq, true);
	DENY(h.radio_drained, true);
#else
	DENY(h.attached, true);
#endif
	DENY(h.draining, true);
	DENY(shiba_client_released, true);
#ifdef TEST_REPEAT
	DENY(h.ram_failed, true);
#endif
	DENY(h.ram_passes, cycle ^ 1);
	DENY(h.ram_attempts, cycle ^ 1);
	DENY(h.ram_restarted, cycle ^ 1);
	DENY(h.ram_stops, cycle ^ 1);
#undef DENY
	assert(!h.lock && h.ram_attempts == cycle && h.ram_passes == cycle);

	/* A failed probe must never permit a retry on that enumeration. */
	check_error = true;
	assert(shiba_wlan_client_begin(&ep) == -EIO);
	check_error = false;
	assert(shiba_wlan_client_begin(&ep) < 0);
	assert(!h.client && !h.client_driver && !h.lock && !writes);
	assert(h.ram_attempts == cycle + 1 && h.ram_passes == cycle);

#ifdef CONFIG_SHIBA_RAM_WLAN_ATTACH
	enum { SUCCESS, MISSING_MAPPING, GATE_ERROR };
	for (int result = SUCCESS; result <= GATE_ERROR; result++) {
		claim_msi(cycle);
		if (result == MISSING_MAPPING)
			mapping = 0;
		assert(shiba_wlan_client_attached(&ep) == (result != MISSING_MAPPING));
		assert(shiba_wlan_client_quiesce(&ep, true));
		gate_error = result == GATE_ERROR;
		release();
		assert(!h.master_attempted && !h.quarantined);
		assert(shiba_wlan_client_released() == (result == SUCCESS));
		assert(h.ram_passes == cycle + (result == SUCCESS));
		/* Duplicate completion must not count as a second success. */
		shiba_client_check_release(&h, &ep);
		assert(h.ram_passes == cycle + (result == SUCCESS));
		assert(shiba_runtime_restore(&h) == (gate_error ? -EIO : 0));
		assert(!memcmp(cfg, initial, sizeof(cfg)));
	}
#endif
}
#endif

#ifndef CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT
static void master(void)
{
	accept(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	ep.is_busmaster = true;
	assert(h.master_attempted && readl(cfg + PCI_COMMAND) == 0x00100406);
}

static void test_master(void)
{
	start();
	reject(true, SHIBA_EP_LO, 4, 0);
	ep.dev.coherent_dma_mask = DMA_BIT_MASK(32);
	reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	ep.dev.coherent_dma_mask = dma;
	h.msi.pci.pp.msi_irq_in_use[0] = 0;
	reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	h.msi.pci.pp.msi_irq_in_use[0] = 1;
	writel(1, cfg + SHIBA_EP_HI);
	reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	writel(0, cfg + SHIBA_EP_HI);
	master();
	reject(false, PCI_COMMAND, 2, PCI_COMMAND_MEMORY);
	reject(true, SHIBA_EP_CTL, 2, SHIBA_EP_OFF);
	assert(shiba_runtime_restore(&h) == -EIO);
	accept(true, 0x80, 4, 0x18006000);
	accept(true, 0x80, 4, 0x18007000);
	accept(true, 0x80, 4, 0x18080000);
	accept(true, 0x74, 4, 0x18001000);
	accept(true, 0x78, 4, 0x1851e000);
	accept(true, 0x84, 4, 0x400000);
	accept(true, 0x8c, 4, 0x18000000);
	accept(true, 0x88, 4, SHIBA_SPROM_RESET | 0x300);
	accept(true, 0x94, 4, SHIBA_EP_CTO);
	assert(shiba_wlan_client_quiesce(&ep, true));
	release();
	assert(!shiba_runtime_restore(&h));
	assert(!memcmp(cfg, initial, sizeof(cfg)));

	/* A dropped BME write still obliges the caller to drain. */
	start();
	dropped = cfg + PCI_COMMAND;
	assert(shiba_runtime_write(&h, true, PCI_COMMAND, 2, SHIBA_EP_RUNNING));
	assert(h.fault && h.master_attempted);
	assert(readw(cfg + PCI_COMMAND) == SHIBA_EP_INTX);
	dropped = NULL;
	assert(shiba_wlan_client_quiesce(&ep, true));
	assert(wait == 1 && barriers == 1);
	release();
	assert(shiba_runtime_restore(&h) == -EIO);
	assert(!memcmp(cfg, initial, sizeof(cfg)));
}

static void start_master(void)
{
	start();
	master();
}

static void check_pinned(bool idle)
{
	assert(!shiba_wlan_client_quiesce(&ep, idle));
	assert(h.quarantined && logs == 1 && h.draining);
	assert(root.ops == &shiba_root_ops && child.ops == &shiba_root_ops);
	assert(!shiba_wlan_client_quiesce(&ep, true) && logs == 1);
	assert(h.client == &ep);
	reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	reject(true, 0x80, 4, 0x18004000);
	/* Parent IRQ dispatch can still be stopped. No PCI/DMA cleanup. */
	shiba_wlan_client_block_irq(&ep);
	assert(irq_synced);
	shiba_wlan_client_end(&ep);
	assert(port.enabled && h.client == &ep);
}

#ifdef TEST_RADIO
/* Model the full client's successful probe, IRQ callback and explicit
 * removal. A receiver event alone is insufficient proof of delivery.
 */
static void test_radio(unsigned int cycle)
{
	enum { SUCCESS, NO_MASTER, NO_EVENT, NO_IRQ, LATE_IRQ, PENDING, NOT_IDLE,
	       GATE_ERROR, LOST_DRAIN, LOST_IRQ, LOST_EVENT,
#ifdef TEST_REPEAT
	       FAILED_STOP, STALE_COUNT, EXHAUSTED,
#endif
	       LIVE_VECTOR };

	for (int result = SUCCESS; result <= LIVE_VECTOR; result++) {
		claim_msi(cycle);
		if (result != NO_MASTER)
			master();
		h.msi.event = result != NO_EVENT;
		if (result == SUCCESS) {
			struct pci_dev stale = ep;

			shiba_wlan_client_irq(&stale);
			assert(!h.radio_irq);
			h.msi.armed = false;
			shiba_wlan_client_irq(&ep);
			assert(!h.radio_irq);
			h.msi.armed = true;
		}
		if (result != NO_IRQ && result != LATE_IRQ)
			shiba_wlan_client_irq(&ep);
		assert(h.radio_irq == (result != NO_MASTER && result != NO_EVENT &&
				       result != NO_IRQ && result != LATE_IRQ));
		assert(!h.radio_drained && !shiba_wlan_client_released());
		if (result == PENDING || result == NOT_IDLE) {
			pending = result == PENDING;
			check_pinned(result != NOT_IDLE);
			assert(!h.radio_drained && !shiba_wlan_client_released());
			assert(h.ram_passes == cycle);
			continue;
		}
		assert(shiba_wlan_client_quiesce(&ep, true));
		assert(h.radio_drained == (result != NO_MASTER));
		assert(wait == h.radio_drained && barriers == h.radio_drained);
		if (result == LATE_IRQ) {
			shiba_wlan_client_irq(&ep);
			assert(!h.radio_irq);
		}
		if (result == LOST_DRAIN)
			h.radio_drained = false;
		if (result == LOST_IRQ)
			h.radio_irq = false;
		if (result == LOST_EVENT)
			h.msi.event = false;
#ifdef TEST_REPEAT
		if (result == FAILED_STOP)
			h.ram_failed = true;
		if (result == STALE_COUNT)
			h.ram_restarted = cycle ^ 1;
		if (result == EXHAUSTED)
			h.ram_restarted = SHIBA_RAM_LINK_CYCLES;
#endif
		if (result == LIVE_VECTOR)
			writel(SHIBA_MSI_VECTOR, dbi + PCIE_MSI_INTR0_STATUS);
		gate_error = result == GATE_ERROR;
		release();
		assert(shiba_wlan_client_released() == (result == SUCCESS));
#ifdef TEST_ACK_PME
		assert(pme.reads == (result == SUCCESS) && !pme.requests && !pme.reports);
#endif
		shiba_client_check_release(&h, &ep);
		assert(h.ram_passes == cycle + (result == SUCCESS));
		assert(shiba_runtime_restore(&h) == (gate_error ? -EIO : 0));
		assert(!memcmp(cfg, initial, sizeof(cfg)));
	}
}

#ifdef TEST_ACK_PME
/* Only acknowledge a pending PME after a clean drain, with the original
 * upper half and the endpoint still owned by the driver. Keep the actual
 * runtime write policy and its internal readback in the path.
 */
static void test_pme(unsigned int cycle)
{
	enum { ACK, BAD_BASELINE, FOREIGN_HIGH, ENABLED, WRONG_STATE, ALL_ONES,
	       READ_ERROR, DROPPED, REASSERTED, VERIFY_ERROR };

	for (int mode = ACK; mode <= VERIFY_ERROR; mode++) {
		u32 before = 0x1234c008;
		bool request = mode == ACK || mode == DROPPED ||
			       mode == REASSERTED || mode == VERIFY_ERROR;
		unsigned int prior;

		claim_msi(cycle);
		master();
		h.msi.event = true;
		shiba_wlan_client_irq(&ep);
		assert(shiba_wlan_client_quiesce(&ep, true));
		shiba_ep.baseline[SHIBA_EP_PMCSR / 4] = 0x12344108;
		switch (mode) {
		case BAD_BASELINE:
			shiba_ep.baseline[SHIBA_EP_PMCSR / 4] &= ~PCI_PM_CTRL_PME_ENABLE;
			break;
		case FOREIGN_HIGH: before ^= BIT(24); break;
		case ENABLED: before |= PCI_PM_CTRL_PME_ENABLE; break;
		case WRONG_STATE: before |= 1; break;
		case ALL_ONES: before = U32_MAX; break;
		case READ_ERROR: pme.fail_read = 1; break;
		case VERIFY_ERROR: pme.fail_read = 2; break;
		case REASSERTED: pme.reassert = true; break;
		}
		writel(before, cfg + SHIBA_EP_PMCSR);
		if (mode == DROPPED)
			dropped = cfg + SHIBA_EP_PMCSR;
		release();
		assert(shiba_wlan_client_released() == (mode == ACK));
		assert(h.ram_passes == cycle + (mode == ACK));
		assert(pme.reports == (mode == ACK) && pme.requests == request);
		assert(pme.reads == (mode == BAD_BASELINE ? 0u :
		       request && mode != DROPPED ? 2u : 1u));
		assert(readl(cfg + SHIBA_EP_PMCSR) ==
		       (mode == ACK || mode == VERIFY_ERROR ? 0x12344008 : before));
		prior = pme.reads;
		assert(!shiba_ram_ack_pme(&h, &ep));
		/* Neither an unbound client nor replaying a healthy release
		 * after a failed check may attempt another acknowledgement.
		 */
		ep.driver = &pcieh;
		shiba_ep.baseline[SHIBA_EP_PMCSR / 4] = 0x12344108;
		dropped = NULL;
		writel(0x1234c008, cfg + SHIBA_EP_PMCSR);
		shiba_client_check_release(&h, &ep);
		ep.driver = NULL;
		assert(h.ram_failed == (mode != ACK));
		assert(shiba_wlan_client_released() == (mode == ACK));
		assert(h.ram_passes == cycle + (mode == ACK));
		assert(pme.reads == prior && pme.requests == request);
		assert(shiba_runtime_restore(&h) == (mode == DROPPED ? -EIO : 0));
	}
}
#endif
#endif

static void test_quiesce(void)
{
	unsigned int i;

	start();
	assert(shiba_wlan_client_quiesce(&ep, true));
	assert(h.draining && !attempt && !wait && !sets && !logs);
	reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
	release();

	for (i = 0; i < 2; i++) {
		start_master();
		fails = i;
		assert(shiba_wlan_client_quiesce(&ep, true));
		assert(h.draining && !h.quarantined && attempt == i + 1 &&
		       reads == i + 4);
		assert(wait == 1 && barriers == 1 && !sets && !logs);
		assert(readw(cfg + PCI_COMMAND) == SHIBA_EP_INTX);
		assert(readw(dbi + PCI_COMMAND) == PCI_COMMAND_MEMORY);
		reject(true, PCI_COMMAND, 2, SHIBA_EP_RUNNING);
		reject(false, PCI_COMMAND, 2, SHIBA_PORT_ON);
		release();
		assert(!shiba_runtime_restore(&h));
		assert(!memcmp(cfg, initial, sizeof(cfg)));
	}
	start_master();
	dropped = cfg + PCI_COMMAND;
	check_pinned(true);
	assert(attempt == 2 && !wait && sets == 1 && transitions == 1 &&
	       reported == 0);
	start_master();
	connected = false;
	check_pinned(true);
	assert(attempt == 2 && !wait && transitions == 1);
	start_master();
	pending = true;
	check_pinned(true);
	assert(wait == 1 && !barriers && transitions == 1);
	start_master();
	status_err = true;
	check_pinned(true);
	assert(wait == 1 && !barriers && transitions == 1);
	start_master();
	status_pending = true;
	check_pinned(true);
	assert(wait == 1 && !barriers && transitions == 1);
	start_master();
	pending = stuck_gpio = true;
	check_pinned(true);
	assert(sets == 2 && !checks && !holds && !transitions &&
	       reported == -EIO);
	start_master();
	pending = low_error = true;
	check_pinned(true);
	assert(sets == 1 && checks == 2 && holds == 1 && !transitions &&
	       reported == -EIO);
	start_master();
	pending = stop_error = true;
	check_pinned(true);
	assert(transitions == 1 && reported == -ETIMEDOUT);
	start_master();
	dropped = dbi + PCI_COMMAND;
	check_pinned(true);
	assert(barriers && !sets && reported == -ENODATA);
	start_master();
	check_pinned(false);
	assert(barriers && !sets && reported == -ENODATA);
	start_master();
	pending = true;
	check_pinned(false);
	assert(!barriers && !sets && reported == -ENODATA);
}
#endif

#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
static void test_thaw_wifi(void)
{
	/* No claim or acceptance marker if the host isn't ready or the
	 * endpoint is unsafe. Start each case with a fresh host.
	 */
	enum { OFFLINE, LOCKED, CLOSING, DRAINING, MASTER, BAD_DMA, BAD_HOST };

	for (int issue = OFFLINE; issue <= BAD_HOST; issue++) {
		prepare_claim(0);
		h.online = issue != OFFLINE;
		h.lock = issue == LOCKED;
		h.closing = issue == CLOSING;
		h.draining = issue == DRAINING;
		ep.is_busmaster = issue == MASTER;
		if (issue == BAD_DMA)
			dma = DMA_BIT_MASK(32);
		check_error = issue == BAD_HOST;
		assert(shiba_wlan_client_begin(&ep) < 0);
		assert(h.lock == (issue == LOCKED) && !h.client && !h.client_driver);
		assert(!writes && !accepted);
		assert(root.bus_flags == PCI_BUS_FLAGS_NO_MSI && child.bus_flags == PCI_BUS_FLAGS_NO_MSI);
	}
	prepare_claim(0);
	assert(!shiba_wlan_client_begin(&ep) && !h.lock && accepted == 1);
	assert(shiba_wlan_client_begin(&ep) < 0 && !h.lock && accepted == 1);
	enable_msi();
	master();
	h.msi.event = true;
	assert(shiba_wlan_client_quiesce(&ep, true));
	assert(h.master_attempted && h.draining && wait == 1 && barriers == 1);
	release();
	assert(h.msi.event && !h.msi.armed && !h.quarantined && !h.fault);
	assert(!shiba_runtime_restore(&h) && !memcmp(cfg, initial, sizeof(cfg)));
	puts("PASS Phosh Wi-Fi claim after thaw, duplicate rejection, MSI and DMA drain");
}
#endif

int main(void)
{
	test_guards();
#ifdef TEST_CLIENT
#ifdef TEST_REPEAT
	const unsigned int cycles = SHIBA_RAM_LINK_CYCLES;
#ifdef CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST
	static_assert(SHIBA_PHOSH_IDLE_CYCLES == 30 && SHIBA_RAM_LINK_CYCLES == 31);
#elif defined(CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST)
	static_assert(SHIBA_RAM_LINK_CYCLES == 4);
#elif defined(CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST)
	static_assert(SHIBA_RAM_LINK_CYCLES == 2);
#else
	static_assert(SHIBA_RAM_LINK_CYCLES == 8);
#endif

	/* Even matching counters must not permit an extra client. */
	prepare_claim(cycles);
	assert(shiba_wlan_client_begin(&ep) < 0);
	assert(!h.client && !h.client_driver && !h.lock && !writes);
	assert(h.ram_passes == cycles && h.ram_attempts == cycles);
#else
	const unsigned int cycles = 2;
#endif
	for (unsigned int cycle = 0; cycle < cycles; cycle++)
		test_claim(cycle);
#elif defined(CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST)
	test_thaw_wifi();
#elif defined(CONFIG_SHIBA_WLAN_CLIENT)
	/* The same claimable endpoint must remain host-only on the PCIe trial.
	 * Catch even transient host lock or PCI reference acquisition above.
	 */
	prepare_claim(0);
#if TEST_PCIE_ONLY
	assert(shiba_wlan_client_begin(&ep) == -EOPNOTSUPP);
	assert(!h.lock && !h.client && !h.client_driver && !reads && !writes);
	assert(root.bus_flags == PCI_BUS_FLAGS_NO_MSI && child.bus_flags == PCI_BUS_FLAGS_NO_MSI);
	puts("PASS Phosh PCIe-only thaw denies the client before ownership or PCI access");
#else
	assert(!shiba_wlan_client_begin(&ep) && !h.lock);
	assert(h.client == &ep && h.client_driver == &pcieh);
	assert(!root.bus_flags && !child.bus_flags);
	puts("PASS ordinary client claims the same idle endpoint");
#endif
#endif
#ifdef CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT
	test_preflight();
	test_attach_failure();
	test_release_failure();
#ifdef CONFIG_SHIBA_RAM_WLAN_ATTACH
	puts("PASS RAM preflight on both enumerations, stale claims and probe failures");
#else
	puts("PASS client preflight, all 65536 BME write rejections, attach and release faults");
#endif
#else
	test_master();
	test_quiesce();
#ifdef TEST_RADIO
	for (unsigned int cycle = 0; cycle < cycles; cycle++)
		test_radio(cycle);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST
	const char *mode = "Phosh endurance";
#elif defined(CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST)
	const char *mode = "Phosh per-wake";
#elif defined(CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST)
	const char *mode = "Phosh resume";
#elif defined(CONFIG_SHIBA_WLAN_AWAKE_TEST)
	const char *mode = "awake";
#else
	const char *mode = "RAM";
#endif
	printf("PASS %s radio claim, IRQ delivery, DMA drain and release on %u enumerations\n",
	       mode, cycles);
#ifdef TEST_ACK_PME
	for (unsigned int cycle = 0; cycle < cycles; cycle++)
		test_pme(cycle);
	puts("PASS drained endpoint PME acknowledgement, foreign fields, read failures and reassertion");
#endif
#endif
	puts("PASS client runtime, MSI order, config ownership, DMA drain and fault containment");
#endif
	return 0;
}
