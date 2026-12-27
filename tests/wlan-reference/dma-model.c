// SPDX-License-Identifier: GPL-2.0-only
/* DMA preflight. Only local buffers and synthetic bus addresses are used. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

typedef uint64_t dma_addr_t;
typedef uint64_t u64;
typedef uint16_t u16;
#define DMA_BIT_MASK(n) ((UINT64_C(1) << (n)) - 1)
#define GFP_KERNEL 0x04
#define __GFP_NORETRY 0x08
#define PAGE_SIZE 4096u
#define PCI_COMMAND 0x04
#define PCI_COMMAND_MEMORY 2
#define PCI_COMMAND_MASTER 4
#define IS_ALIGNED(a, n) (!((a) & ((n) - 1)))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(*(a)))
#define __free(fn) __attribute__((cleanup(drop_##fn)))
#define builtin_pci_driver(drv)
#define dma_wmb() ((void)0)
enum dma_data_direction { DMA_BIDIRECTIONAL, DMA_TO_DEVICE };
struct mutex {
	bool busy;
};
struct device_node {
	struct device_node *parent;
};
struct device {
	struct device *parent;
	struct device_node *of_node;
	u64 *dma_mask;
	u64 coherent_dma_mask;
	u64 bus_dma_limit;
	void *dma_range_map;
	void *driver;
	void *drvdata;
};
struct pci_bus {
	struct pci_dev *self;
	void *ops;
	void *sysdata;
};
struct pci_dev {
	struct device dev;
	struct pci_bus *bus;
	unsigned int devfn, vendor, device, subsystem_vendor, subsystem_device,
		class, revision;
	bool is_busmaster, msi, enabled;
	void *driver;
};

struct pci_device_id {
	int unused;
};
struct pci_driver {
	const char *name;
	int (*probe)(struct pci_dev *, const struct pci_device_id *);
};
struct shiba_host {
	struct mutex lock;
	struct pci_bus *root, *child;
	struct {
		struct device *port;
	} link;
	bool online, closing;
	unsigned int ram_stops, ram_attempts, ram_passes;
	bool ram_restarted, msg_failed;
	void *msg_owner;
};

static struct device_node rootnode, pcie, mmu;
static struct device_node *of_root = &rootnode;
static unsigned int shiba_host_ops;
static struct {
	int driver;
} shiba_host_driver;
static struct {
	struct device dev;
} bridge;
static struct device platform;
static struct pci_dev ep, port;
static struct pci_bus root, child;
static struct shiba_host h;
static u64 streaming_mask;
static unsigned int cases;

struct fault {
	unsigned int masks, drop, denied, cmd_bad, cmd_err;
	bool coherent, coherent_of, map, hasops, no_mmu, mmu_live;
	bool rtl, no_override, wrong_shape, bad_port, no_core, supplier;
	bool limit, small, ring_fail, vector_fail;
	u64 required;
	const char *prop;
	unsigned int packet_fail, map_fail, sync_fail, data_fail, corrupt;
	u64 addr[3];
};
static struct fault fail;
static struct {
	unsigned int writes, reads, success, packet, maps, unmaps, syncs;
	unsigned int device_sync, checked, frees, ring_frees, vectors;
	char *ring, *buf;
	bool mapped, cpu;
	enum dma_data_direction dir;
	u64 active;
} seen;

static void drop_device_node(struct device_node **p)
{
	(void)p;
}

static struct device_node *of_find_node_by_path(const char *p)
{
	assert(!strcmp(p, "/sysmmu@131C0000"));
	return fail.no_mmu ? NULL : &mmu;
}

static bool of_device_is_compatible(struct device_node *np, const char *name)
{
	assert(np == &mmu && !strcmp(name, "samsung,pcie-sysmmu"));
	return !fail.wrong_shape;
}

static bool shiba_wlan_port(struct device_node *np)
{
	assert(np == &pcie);
	return !fail.bad_port;
}

static int of_property_read_string(struct device_node *np, const char *key,
				   const char **out)
{
	if (np == &mmu) {
		assert(!strcmp(key, "status"));
		*out = fail.mmu_live ? "okay" : "disabled";
		return 0;
	}
	assert(np == &pcie);
	if (fail.prop && !strcmp(fail.prop, key))
		return -ENOENT;
	if (!strcmp(key, "use-sysmmu"))
		*out = fail.rtl ? "true" : "disabled";
	else {
		assert(!strcmp(key, "use-cache-coherency"));
		*out = fail.no_core ? "true" : "false";
	}
	return 0;
}

static bool of_property_present(struct device_node *np, const char *key)
{
	if (np == of_root)
		return fail.supplier;
	assert(np == &pcie);
	return fail.prop && !strcmp(key, fail.prop);
}

static bool of_dma_is_coherent(struct device_node *np)
{
	return fail.coherent_of;
}

static bool dev_is_dma_coherent(struct device *dev)
{
	return fail.coherent;
}

static bool device_iommu_mapped(struct device *dev)
{
	return fail.map;
}

static bool get_dma_ops(struct device *dev)
{
	return fail.hasops;
}

static bool device_has_driver_override(struct device *dev)
{
	return !fail.no_override;
}

static void *dev_get_drvdata(struct device *dev)
{
	return dev->drvdata;
}

static typeof(bridge) *pci_find_host_bridge(struct pci_bus *b)
{
	return &bridge;
}

static bool mutex_trylock(struct mutex *m)
{
	if (m->busy)
		return false;
	m->busy = true;
	return true;
}

static void mutex_unlock(struct mutex *m)
{
	assert(m->busy);
	m->busy = false;
}

static bool pci_is_enabled(struct pci_dev *d)
{
	return d->enabled;
}

static bool pci_dev_msi_enabled(struct pci_dev *d)
{
	return d->msi;
}

static int pci_read_config_word(struct pci_dev *d, unsigned int pos, u16 *value)
{
	assert(pos == PCI_COMMAND);
	assert(d == ((seen.reads & 1) ? &ep : &port));
	seen.reads++;
	if (fail.cmd_err == seen.reads)
		return -EIO;
	*value = PCI_COMMAND_MEMORY |
		 (fail.cmd_bad == seen.reads ? PCI_COMMAND_MASTER : 0);
	return 0;
}

static int set_mask(struct device *dev, u64 new, bool coh)
{
	assert(!seen.ring && !seen.mapped && !seen.buf);
	assert(dev == &ep.dev);
	assert(new == DMA_BIT_MASK(32) || new == DMA_BIT_MASK(36));
	seen.writes++;
	if ((fail.corrupt && seen.writes >= 3) || fail.denied == seen.writes)
		return -EIO;
	if (fail.drop != seen.writes)
		*(coh ? &dev->coherent_dma_mask : dev->dma_mask) = new;
	return 0;
}

static int dma_set_mask(struct device *dev, u64 v)
{
	return set_mask(dev, v, false);
}

static int dma_set_coherent_mask(struct device *dev, u64 v)
{
	return set_mask(dev, v, true);
}

static bool dma_addressing_limited(struct device *dev)
{
	return fail.limit;
}

static u64 dma_get_required_mask(struct device *dev)
{
	return fail.required;
}

static size_t dma_max_mapping_size(struct device *dev)
{
	return fail.small ? 128 : (1 << 18);
}

static unsigned int fls64(u64 x)
{
	return x ? 64 - __builtin_clzll(x) : 0;
}

static void *dma_alloc_coherent(struct device *dev, size_t size,
				dma_addr_t *addr, int flags)
{
	assert(!seen.ring && !seen.buf && !seen.mapped);
	assert(*dev->dma_mask == DMA_BIT_MASK(36) &&
	       dev->coherent_dma_mask == DMA_BIT_MASK(36));
	assert(size == PAGE_SIZE && (flags & GFP_KERNEL));
	*addr = fail.addr[0];
	if (fail.ring_fail)
		return NULL;
	seen.ring = aligned_alloc(size, size);
	assert(seen.ring);
	return seen.ring;
}

static void dma_free_coherent(struct device *dev, size_t size, void *buf,
			      dma_addr_t addr)
{
	assert(addr == fail.addr[0] && size == PAGE_SIZE && buf == seen.ring);
	free(buf);
	seen.ring = NULL;
	seen.ring_frees++;
}

static void *kmalloc(size_t size, int flags)
{
	assert(!seen.ring && !seen.buf && !seen.mapped && size == PAGE_SIZE &&
	       (flags & GFP_KERNEL));
	seen.packet++;
	if (fail.packet_fail == seen.packet)
		return NULL;
	seen.buf = aligned_alloc(size, size);
	assert(seen.buf);
	return seen.buf;
}

static void drop_kfree(void **buf)
{
	if (*buf) {
		assert(*buf == seen.buf && !seen.mapped);
		free(*buf);
		seen.buf = NULL;
		seen.frees++;
	}
}

static dma_addr_t dma_map_single(struct device *dev, void *buf, size_t size,
				 enum dma_data_direction dir)
{
	assert(!seen.mapped && buf == seen.buf && size == PAGE_SIZE);
	assert(dir == (seen.packet == 1 ? DMA_TO_DEVICE : DMA_BIDIRECTIONAL));
	assert(*dev->dma_mask == DMA_BIT_MASK(36) &&
	       dev->coherent_dma_mask == DMA_BIT_MASK(36));
	seen.maps++;
	if (fail.map_fail == seen.packet)
		return UINT64_MAX;
	seen.mapped = true;
	seen.dir = dir;
	seen.active = fail.addr[seen.packet];
	return seen.active;
}

static bool dma_mapping_error(struct device *dev, dma_addr_t addr)
{
	seen.checked++;
	return addr == UINT64_MAX;
}

static bool dma_need_sync(struct device *dev, dma_addr_t addr)
{
	assert(seen.mapped && addr == seen.active);
	return fail.sync_fail != seen.packet;
}

static void verify_op(struct device *dev, dma_addr_t addr, size_t size,
		      enum dma_data_direction dir)
{
	assert(seen.mapped && addr == seen.active && size == PAGE_SIZE &&
	       dir == seen.dir);
	assert(dev == &ep.dev && seen.checked == seen.packet);
}

static void dma_sync_single_for_cpu(struct device *dev, dma_addr_t addr,
				    size_t size, enum dma_data_direction dir)
{
	verify_op(dev, addr, size, dir);
	assert(!seen.cpu);
	seen.cpu = true;
	seen.syncs++;
}

static void dma_sync_single_for_device(struct device *dev, dma_addr_t addr,
				       size_t size, enum dma_data_direction dir)
{
	verify_op(dev, addr, size, dir);
	assert(seen.cpu);
	seen.cpu = false;
	seen.device_sync++;
}

static void dma_unmap_single(struct device *dev, dma_addr_t addr, size_t size,
			     enum dma_data_direction dir)
{
	verify_op(dev, addr, size, dir);
	assert(!seen.cpu);
	seen.mapped = false;
	seen.unmaps++;
}

static void *memchr_inv(void *buf, int byte, size_t count)
{
	char *p = buf;
	assert(!seen.mapped || seen.cpu);
	assert(count == PAGE_SIZE);
	for (size_t i = 0; i < count; ++i)
		assert((unsigned char)p[i] == byte);
	/* One coherent-ring check and two checks per streaming buffer. */
	if (fail.data_fail == 1 + seen.packet * 2 - seen.cpu)
		return p;
	return NULL;
}

static void record(const char *fmt, unsigned int ram, unsigned int ring,
		   unsigned int tx, unsigned int rx)
{
	assert(!strcmp(
		fmt,
		"preflight mask=36 ram=%u coherent=%u tx=%u rx=%u sync=2 restored=32 master=0\n"));
	assert(ram == 34 && ring == 33 && tx == 36 && rx == 32);
	assert(!seen.mapped && !seen.ring && !seen.buf && seen.reads == 4);
	assert(streaming_mask == DMA_BIT_MASK(32) &&
	       ep.dev.coherent_dma_mask == DMA_BIT_MASK(32));
	seen.success++;
}

#ifdef CONFIG_SHIBA_RAM_WLAN_RESOURCES
#define CONFIG_SHIBA_WLAN_MSI_PREFLIGHT 1
/* The separate vector model exercises the actual PCI MSI transaction. */
static int shiba_msg_cycle(struct shiba_host *host, struct pci_dev *dev)
{
	assert(host == &h && h.lock.busy && dev == &ep);
	assert(seen.success == 1 && seen.reads == 4 && !seen.vectors);
	assert(seen.syncs == 2 && seen.unmaps == 2 && seen.ring_frees == 1 && seen.frees == 2);
	assert(h.ram_attempts == h.ram_stops + 1 && h.ram_passes == h.ram_stops);
	seen.vectors++;
	return fail.vector_fail ? -EIO : 0;
}
#define dev_err(dev, ...) assert(fail.corrupt || fail.map_fail || fail.vector_fail || fail.cmd_bad)
#else
#define dev_err(dev, ...) assert(fail.corrupt)
#endif

#define dev_info(dev, ...) record(__VA_ARGS__)

#define CONFIG_SHIBA_WLAN_DMA_PREFLIGHT 1
#include "shiba-wlan-dma.h"

static void init(void)
{
	memset(&seen, 0, sizeof(seen));
	memset(&fail, 0, sizeof(fail));
	root = (struct pci_bus){ .ops = &shiba_host_ops, .sysdata = &h };
	child = (struct pci_bus){ .self = &port,
				  .ops = &shiba_host_ops,
				  .sysdata = &h };
	h = (struct shiba_host){ .root = &root,
				 .child = &child,
				 .online = true,
				 .link.port = &platform };
	platform = (struct device){ .driver = &shiba_host_driver.driver,
				    .drvdata = &h,
				    .of_node = &pcie };
	pcie.parent = of_root;
	bridge.dev.parent = &platform;
	streaming_mask = DMA_BIT_MASK(32);
	ep = (struct pci_dev){ .vendor = 0x14e4,
			       .device = 0x4444,
			       .subsystem_vendor = 0x14e4,
			       .subsystem_device = 0x4398,
			       .class = 0x028000,
			       .revision = 3,
			       .bus = &child,
			       .dev = { .dma_mask = &streaming_mask,
					.coherent_dma_mask =
						DMA_BIT_MASK(32) } };
	port = (struct pci_dev){ .bus = &root };
	fail.required = DMA_BIT_MASK(34);
	fail.addr[0] = 0x100000000ULL;
	fail.addr[1] = (1ULL << 36) - PAGE_SIZE;
	fail.addr[2] = 0x90000000;
}

static void cleanup(bool ok)
{
	assert(!seen.mapped && !seen.ring && !seen.buf);
	assert(seen.syncs == seen.device_sync && seen.checked == seen.maps &&
	       !seen.cpu);
	assert(seen.maps == seen.unmaps + !!fail.map_fail);
	assert(seen.success == ok);
	if (seen.writes && !fail.corrupt)
		assert(shiba_dma_masks(&ep.dev, DMA_BIT_MASK(32)));
	cases++;
}

/* Refused probe requests must not change the DMA mask. */
#define REFUSE(change)                                         \
	do {                                                   \
		init();                                        \
		change;                                        \
		assert(shiba_dma_driver.probe(&ep, NULL) < 0); \
		assert(!seen.writes);                          \
		cleanup(false);                                \
	} while (0)

/* A failed preflight must unwind its buffers, mappings and mask updates. */
#define BAD(change)                                   \
	do {                                          \
		init();                               \
		change;                               \
		assert(shiba_dma_preflight(&ep) < 0); \
		cleanup(false);                       \
	} while (0)

#ifdef CONFIG_SHIBA_RAM_WLAN_RESOURCES
static void ram_probes(void)
{
	REFUSE(h.ram_stops = 1);
	REFUSE(h.ram_restarted = true);
	REFUSE(h.ram_attempts = 1);
	REFUSE(h.ram_passes = 1);
	REFUSE(h.msg_owner = &h);
	REFUSE(h.msg_failed = true);

	init();
	for (unsigned int cycle = 1; cycle <= 2; cycle++) {
		struct shiba_host ready = h;

		/* Rewind to the same host for each fault. Carry only the last,
		 * successful result across the simulated stop and restart.
		 */
		enum { MAP_FAIL, VECTOR_FAIL, MASTER_AFTER_FREE, PASS };
		for (int fault = MAP_FAIL; fault <= PASS; fault++) {
			init();
			h = ready;
			fail.map_fail = fault == MAP_FAIL ? 2 : 0;
			fail.vector_fail = fault == VECTOR_FAIL;
			fail.cmd_bad = fault == MASTER_AFTER_FREE ? 6 : 0;
			int ret = shiba_dma_driver.probe(&ep, NULL);

			assert(ret == (fault == PASS ? 0 : -EIO));
			assert(h.ram_attempts == cycle && h.ram_passes == cycle - (fault != PASS));
			assert(!h.lock.busy && seen.vectors == (fault != MAP_FAIL));
			if (fault >= MASTER_AFTER_FREE)
				assert(seen.reads == 6);
			unsigned int writes = seen.writes;
			assert(shiba_dma_driver.probe(&ep, NULL) < 0);
			assert(!h.lock.busy && seen.writes == writes && h.ram_attempts == cycle);
			cleanup(fault != MAP_FAIL);
		}
		h.ram_stops++;
		h.ram_restarted = true;
	}
	/* Two successful cycles do not grant a third probe. */
	assert(shiba_dma_driver.probe(&ep, NULL) < 0 && h.ram_attempts == 2);
}
#endif

int main(void)
{
	const char *props[] = { "use-sysmmu", "use-cache-coherency",
				"dma-ranges", "memory-region",
				"iommus",     "iommu-map",
				"s2mpu",      "s2mpus" };
	REFUSE(fail.no_override = true);
	REFUSE(ep.devfn = 1);
	REFUSE(ep.device++);
	REFUSE(ep.vendor++);
	REFUSE(ep.subsystem_vendor++);
	REFUSE(ep.subsystem_device++);
	REFUSE(ep.revision++);
	REFUSE(ep.class++);
	REFUSE(child.ops = NULL);
	REFUSE(child.self = NULL);
	REFUSE(child.sysdata = NULL);
	REFUSE(bridge.dev.parent = NULL);
	REFUSE(platform.driver = NULL);
	REFUSE(h.lock.busy = true);
	REFUSE(h.online = false);
	REFUSE(h.closing = true);
	REFUSE(h.child = NULL);
	REFUSE(h.root = NULL);
	REFUSE(root.ops = NULL);
	REFUSE(h.link.port = NULL);
	REFUSE(port.driver = &h);
	REFUSE(fail.no_mmu = true);
	REFUSE(fail.mmu_live = true);
	REFUSE(fail.wrong_shape = true);
	REFUSE(fail.bad_port = true);
	REFUSE(fail.rtl = true);
	REFUSE(fail.no_core = true);
	REFUSE(fail.supplier = true);
	REFUSE(fail.coherent = true);
	REFUSE(fail.coherent_of = true);
	REFUSE(fail.map = true);
	REFUSE(fail.hasops = true);
	REFUSE(ep.dev.dma_range_map = &platform);
	REFUSE(ep.dev.bus_dma_limit = UINT32_MAX);
	for (unsigned int i = 0; i < ARRAY_SIZE(props); ++i)
		REFUSE(fail.prop = props[i]);
	BAD(ep.dev.dma_mask = NULL);
	BAD(streaming_mask = 0);
	BAD(ep.dev.coherent_dma_mask = 0);
	BAD(port.enabled = true);
	BAD(ep.enabled = true);
	BAD(port.is_busmaster = true);
	BAD(ep.is_busmaster = true);
	BAD(port.msi = true);
	BAD(ep.msi = true);
	BAD(fail.limit = true);
	BAD(fail.small = true);
	BAD(fail.required = 0);
	BAD(fail.required = DMA_BIT_MASK(37));
	BAD(fail.ring_fail = true);
	BAD(fail.corrupt = 1);
	assert(seen.writes == 6 && seen.reads == 4);
	for (unsigned int i = 1; i <= 4; i++) {
		BAD(fail.denied = i);
		BAD(fail.drop = i);
		BAD(fail.cmd_bad = i);
		BAD(fail.cmd_err = i);
	}
	for (unsigned int i = 1; i <= 2; i++) {
		BAD(fail.packet_fail = i);
		BAD(fail.map_fail = i);
		BAD(fail.sync_fail = i);
	}
	for (unsigned int i = 1; i <= 5; i++)
		BAD(fail.data_fail = i);
	for (unsigned int i = 0; i < 3; i++) {
		BAD(fail.addr[i] = 0);
		BAD(fail.addr[i] = 1ULL << 36);
		BAD(fail.addr[i] = 0x20000001);
		BAD(fail.addr[i] = UINT64_MAX - PAGE_SIZE + 1);
	}
#ifdef CONFIG_SHIBA_RAM_WLAN_RESOURCES
	ram_probes();
	printf("RAM DMA and masked vector preflight passed %u scenarios.\n", cases);
#else
	init();
	assert(!shiba_dma_driver.probe(&ep, NULL));
	assert(!h.lock.busy && seen.syncs == 2 && seen.device_sync == 2 &&
	       seen.unmaps == 2);
	assert(seen.ring_frees == 1 && seen.frees == 2);
	cleanup(true);
	/* The successful probe consumes the single allowed attempt. */
	REFUSE((void)0);
	printf("DMA host preflight passed %u scenarios.\n", cases);
#endif
}
