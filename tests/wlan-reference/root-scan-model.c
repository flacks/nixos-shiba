// SPDX-License-Identifier: GPL-2.0-only
/* Run the actual shadow and live configuration callbacks and teardown. The host
 * supplies PCI objects and replays the writes checked by pci-scan-model.h.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <linux/pci_regs.h>
#include "root-setup-model.h"

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define __iomem
#define BIT(n) (1U << (n))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define PCIBIOS_DEVICE_NOT_FOUND 134
#define PCIBIOS_SET_FAILED 136
#define PCIBIOS_SUCCESSFUL 0
#define PCI_CLASS_BRIDGE_PCI_NORMAL 0x060400
#define PCI_D0 0
#define PCI_ROM_RESOURCE 6
#define PCI_BUS_FLAGS_NO_EXTCFG 8
#define PCI_BUS_FLAGS_NO_MSI 1
#define pr_err(...) (++errors)
#define pr_info(...) (++reports)
#define LIST_HEAD(n) int n = 0
#define list_empty(list) (!*(list))
#define DECLARE_PCI_FIXUP_HEADER(v, d, fn)
struct task_struct { int dummy; };
static struct task_struct owner, other, *current = &owner;
struct pci_host_bridge { int native_ltr; };
struct pci_bus {
    struct pci_host_bridge *bridge;
    struct pci_dev *self;
    struct pci_bus *parent;
    struct pci_ops *ops;
    unsigned bus_flags, number;
};
struct pci_ops {
    int (*read)(struct pci_bus *, unsigned, int, int, u32 *);
    int (*write)(struct pci_bus *, unsigned, int, int, u32);
    void (*remove_bus)(struct pci_bus *);
};
struct pci_dev {
    bool non_mappable_bars;
    bool dev, driver, config_rrs_sv, broken_intx_masking, pme_support;
    struct pci_bus *bus, *subordinate;
    int subsystem_vendor, subsystem_device;
    int vendor, device, class, revision, hdr_type, cfg_size, pcie_cap, pm_cap, msi_cap;
    int current_state;
    unsigned int len[7];
};
static struct pci_bus bus, wrong_bus, child;
static struct pci_dev port, ep;
static bool combined, online, child_registered, ep_scanned;
static struct pci_host_bridge host;
static struct pci_ops *ops;
static int errors, reports, locked, created, stopped, removed, freed;
static unsigned int fault, index_fault, changes, samples;
static u32 live[64], saved[64];
enum { OK, NO_HOST, NO_FUNCTION, BAD_OFFSET, BAD_WIDTH, BAD_VALUE, MISSING,
       WRONG_CLASS, BOUND, CHILD, UNREGISTERED, BAD_SIZE, BAD_PM, LINGER,
       EXTRA, NO_STOP, EARLY_STOP, OTHER_FUNCTION, UNSUPPORTED, OVER_LIMIT,
       CHILD_CONFLICT, NO_CHILD, FAILED_CHILD, CHILD_GONE, NO_EP, EP_LINGER,
       WRONG_SUBSYSTEM, EP_BAD_SIZE,
       REVERSE_STOP, NO_EP_STOP, NO_CHILD_REMOVE, REVERSE_REMOVE,
       NO_APERTURE, NO_WINDOW, BAD_CLAIM, DECODE_PENDING, LIVE_ERROR, LIVE_DRIFT,
       DROP, READBACK, ROUTE, SAMPLE_DRIFT, FOREIGN_BAR, PENDING_PME,
       ROOT_PME, LINK_LOST, STUCK_PAIR, STUCK_PME };

static bool claiming;
static struct resource { struct resource *parent, *child; } iomem_resource, shiba_aperture;
static int request_resource(struct resource *parent, struct resource *res)
{
    assert(claiming && locked && parent == &iomem_resource && res == &shiba_aperture);
    assert(!res->parent);
    if (fault == NO_APERTURE) return -EBUSY;
    res->parent = parent;
    return 0;
}
static void pci_add_resource(int *list, struct resource *res)
{
    assert(!*list && res == &shiba_aperture && res->parent == &iomem_resource);
    *list = fault != NO_WINDOW;
}
static void pci_free_resource_list(int *list) { *list = 0; }
static int release_resource(struct resource *res)
{
    assert(locked && res == &shiba_aperture && res->parent == &iomem_resource);
    assert(!res->child && created == freed);
    res->parent = NULL;
    return 0;
}
static u32 endpoint[64], original[64];
static unsigned ep_samples, ep_failure, ep_change, live_reads;
struct shiba_phy_io { u32 *bridge; bool decode_pending; };
static struct shiba_phy_io regs = { .bridge = live };

static const struct root_request ep_requests[] = {
    {4, 2, 0x400}, {4, 2, 0}, {0x10, 4, ~0U}, {0x10, 4, 4}, {0x14, 4, ~0U}, {0x14, 4, 0},
    {0x18, 4, ~0U}, {0x18, 4, 4}, {0x1c, 4, ~0U}, {0x1c, 4, 0}, {0x20, 4, ~0U}, {0x20, 4, 12},
    {0x24, 4, ~0U}, {0x24, 4, 0}, {0x30, 4, 0xfffff800}, {0x30, 4, 0},
    {0xbc, 2, 0}, {0x4c, 2, 0xc008}
};
#include "live-config-model.h"

static int shiba_claim_layout(struct pci_dev *bridge, struct pci_dev *dev, struct shiba_phy_io *io)
{
    assert(locked && claiming && shiba_aperture.parent && bridge == &port && dev == &ep);
    assert(io == &regs && dev->non_mappable_bars && !stopped);
    if (direct) {
        assert(!injected && stores == 34);
        assert(!memcmp(saved, live, sizeof(live)));
        assert(endpoint[0x4c/4] == 0x4008);
    }
    io->decode_pending = fault == DECODE_PENDING;
    return fault == BAD_CLAIM || io->decode_pending ? -EIO : 0;
}

static bool expect_read(struct pci_bus *b, int pos, int width, u32 expected);

static int read_ep(void *ctx, u32 off, u32 *value)
{
    assert(ctx == endpoint && !(off & 3));
    assert(off <= 0x24 || off == 0x2c || off == 0x30 || off == 0x34 || off == 0x3c ||
           off == 0x48 || off == 0x4c || off == 0x58 || off == 0x68 ||
           (off >= 0xac && off <= 0xbc) || (off >= 0xd0 && off <= 0xd8));
    if (++ep_samples == ep_failure) return -EIO;
    *value = endpoint[off/4] ^ (ep_change == ep_samples);
    return 0;
}

static u32 readl(void *addr)
{
    if (direct && created) return config_read(addr);
    unsigned int offset = (u32 *)addr - live;
    assert(offset < 64 && offset != 0x90/4);
    assert(offset <= 0x44/4 || offset == 0x50/4 ||
           (offset >= 0x70/4 && offset <= 0x80/4) ||
           offset == 0x8c/4 || (offset >= 0x94/4 && offset <= 0xa0/4));
    return live[offset] ^ (++samples == changes);
}
static void pci_lock_rescan_remove(void) { assert(!locked++); }
static void pci_unlock_rescan_remove(void) { assert(locked-- == 1); }
static struct pci_bus *pci_create_root_bus(void *parent, int number, struct pci_ops *callbacks,
                                          void *sysdata, int *resources)
{
    assert(locked && !parent && !number && !sysdata && !!*resources == claiming);
    if (fault == NO_HOST) return NULL;
    ops = callbacks;
    created++;
    bus = (struct pci_bus){.bridge = &host};
    host.native_ltr = 1;
    return &bus;
}
#define pci_domain_nr(b) 7
#define to_pci_host_bridge(p) (p)
#define device_is_registered(d) (*(d))
#define pci_resource_len(d, i) ((d)->len[i])
static struct pci_bus *pci_find_bus(int domain, int number)
{
    assert(locked && domain == 7 && (number == 0 || number == 1));
    if (number) {
        if (removed) return fault == EP_LINGER ? &child : NULL;
        if (fault == CHILD_CONFLICT) return &child;
        return child_registered && fault != CHILD_GONE ? &child : NULL;
    }
    return ((!removed && created) || (removed && fault == LINGER)) ? &bus : NULL;
}
static struct pci_bus *pci_add_new_bus(struct pci_bus *b, struct pci_dev *dev, int number)
{
    assert(locked && b == &bus && number == 1 && dev == &port && !dev->subordinate);
    assert(fault != CHILD_CONFLICT);
    if (direct) assert(!injected && stores == 16 && !memcmp(saved, live, sizeof(live)));
    if (fault == NO_CHILD) return NULL;
    child = (struct pci_bus){.number = 1, .parent = b, .self = dev, .ops = ops, .bus_flags = b->bus_flags};
    /* pci_set_bus_speed() reads the parent before registering the child. */
    expect_read(b, 0x7c, 4, 0);
    expect_read(b, 0x82, 2, 0);
    expect_read(b, 0xa2, 2, 0);
    dev->subordinate = &child;
    if (fault == FAILED_CHILD) return NULL;
    child_registered = true;
    return &child;
}
static void pci_remove_root_bus(struct pci_bus *);
static void pci_free_host_bridge(struct pci_host_bridge *);
static void pci_stop_root_bus(struct pci_bus *);
static struct pci_dev *pci_scan_single_device(struct pci_bus *, int);
#include "shiba-wlan-root-scan.h"

static void pci_remove_root_bus(struct pci_bus *b)
{
    assert(b == &bus && stopped && locked && !removed++);
    assert(!shiba_root.owner && !shiba_live_io);
    assert(ops->write(b, 0, 4, 2, 0) == PCIBIOS_SET_FAILED);
    if (fault == REVERSE_REMOVE) ops->remove_bus(b);
    if (child_registered) {
        assert(port.subordinate == &child);
        assert(ops->write(&child, 0, 4, 2, 0) == PCIBIOS_SET_FAILED);
        if (fault != NO_CHILD_REMOVE) ops->remove_bus(&child);
        port.subordinate = NULL;
    }
    if (fault != REVERSE_REMOVE) ops->remove_bus(b);
}
static void pci_free_host_bridge(struct pci_host_bridge *h)
{
    assert(h == &host && removed && locked && !freed++);
}

/* Hardware keeps its initial words even while PCI sizes the shadow BARs. */
static int shiba_live_read(struct shiba_phy_io *io, bool downstream, u32 off, u32 *value)
{
    assert(!direct && online && locked && !removed && io == &regs && io == shiba_live_io);
    assert(current == &owner && shiba_root.owner == current && !shiba_root.failed);
    assert(!(off & 3) && (downstream ? shiba_ep_word(off) : shiba_root_word(off)));
    assert(!downstream || child_registered);
    ++live_reads;
    if (fault >= LIVE_ERROR) assert(live_reads <= index_fault);
    if (fault == LIVE_ERROR && live_reads == index_fault) return -EIO;
    *value = (downstream ? endpoint : live)[off/4] ^ (fault == LIVE_DRIFT && live_reads == index_fault);
    return 0;
}

static bool expect_read(struct pci_bus *b, int pos, int width, u32 expected)
{
    u32 v;
    int ret = ops->read(b, 0, pos, width, &v);
    if ((direct && injected && ret) ||
        (!direct && fault >= LIVE_ERROR && live_reads == index_fault)) {
        assert(ret && v == ~0U && shiba_root.failed);
        assert(ops->read(b, 0, 0, 4, &v) && v == ~0U);
        return false;
    }
    assert(!ret && v == expected);
    return true;
}

/* Run the same route checks around the root capture as on the Pixel. */
static unsigned checks, fail_check;

static int shiba_cfg_check(struct shiba_phy_io *io, bool live_route, bool enabled)
{
    assert(io == &regs && live_route && enabled && !ep_samples);
    assert(checks < 2 && samples == (checks ? 58 : 0));
    return ++checks == fail_check ? -EIO : 0;
}

static int shiba_cfg_word(struct shiba_phy_io *io, u32 off, u32 *value)
{
    assert(io == &regs && checks == 2 && samples == 58);
    return read_ep(endpoint, off, value);
}

#include "scan-capture.h"

static void pci_read_config_word(struct pci_dev *dev, int pos, u16 *value)
{
    u32 v;
    assert(dev == &port || dev == &ep);
    ops->read(dev->bus, 0, pos, 2, &v);
    *value = v;
}
static void pci_write_config_word(struct pci_dev *dev, int pos, u16 value)
{
    assert(dev == &port || dev == &ep);
    ops->write(dev->bus, 0, pos, 2, value);
}
#include "root-pme.h"

static struct pci_dev *pci_scan_single_device(struct pci_bus *b, int fn)
{
    static const u32 ep_results[] = {
        0x400, 0, 0xffff0004, 4, ~0U, 0, 0xffc00004, 4, ~0U, 0,
        0xfff0000c, 12, ~0U, 0, 0, 0, 0, 0x4008
    };
    static const u32 results[] = {
        0x10, 0x400, 0, 0xfff00004, 4, ~0U, 0, 0xffff0000, 0, 0xe0f0, 0, ~0U, 0, 2, 8
    };
    bool downstream = b == &child;
    struct shiba_root_image *image = downstream ? &shiba_ep : &shiba_root;
    struct pci_dev *dev = downstream ? &ep : &port;
    const u32 *expected = downstream ? ep_results : results;
    unsigned count = downstream ? ARRAY_SIZE(ep_requests) : ARRAY_SIZE(root_requests);
    u32 v;
    assert(locked && (b == &bus || child_registered) && !fn && !host.native_ltr && b->bus_flags == 9);
    assert(shiba_root.owner == current && image->bus == b);
    current = &other;
    assert(ops->read(b, 0, 0, 4, &v) && v == ~0U);
    assert(ops->write(b, 0, 0x8c, 2, 0x10));
    current = &owner;
    assert(ops->read(&wrong_bus, 0, 0, 4, &v) && !shiba_root.failed);
    if (fault == NO_FUNCTION || (downstream && fault == NO_EP)) return NULL;
    if (!expect_read(b, 0, 4, downstream ? 0x444414e4 : 0xa5a5144d) ||
        !expect_read(b, 8, 4, downstream ? 0x02800003 : 0x06040001) ||
        !expect_read(b, 0xb, 1, downstream ? 2 : 6) || !expect_read(b, 6, 2, 0x10))
        return NULL;
    if (downstream) {
        if (!expect_read(&bus, 0x80, 2, 0)) return NULL;
        ep_scanned = true;
        ep = (struct pci_dev){
            .bus = b, .dev = true, .vendor = 0x14e4, .device = 0x4444, .class = 0x028000,
            .subsystem_vendor = 0x14e4, .subsystem_device = fault == WRONG_SUBSYSTEM ? 0 : 0x4398,
            .revision = 3, .cfg_size = 256, .pcie_cap = 0xac, .pm_cap = 0x48, .msi_cap = 0x58,
            .pme_support = true, .len = {0x10000, [2] = 0x400000, [4] = fault == EP_BAD_SIZE ? 0 : 0x100000},
        };
    } else {
        port = (struct pci_dev){
            .bus = b, .dev = true, .vendor = 0x144d, .device = 0xa5a5, .class = 0x060400,
            .revision = 1, .hdr_type = 1, .cfg_size = 256, .pcie_cap = 0x70,
            .pm_cap = 0x40, .msi_cap = 0x50, .config_rrs_sv = true, .pme_support = true,
            .len = {0x100000, [6] = 0x10000},
        };
    }
    if (downstream) {
        current = &other;
        shiba_scan_no_mmap(dev);
        assert(!dev->non_mappable_bars);
        current = &owner;
        b->ops = NULL;
        shiba_scan_no_mmap(dev);
        assert(!dev->non_mappable_bars);
        b->ops = ops;
        shiba_scan_no_mmap(dev);
        assert(dev->non_mappable_bars);
    }
    bool test = downstream == combined;
    if (test) {
        if (fault == UNREGISTERED) dev->dev = false;
        if (fault == WRONG_CLASS) dev->class = 0;
        if (fault == BAD_SIZE) dev->len[0] = 0;
        if (fault == BAD_PM) dev->current_state = 1;
        if (fault == CHILD) dev->subordinate = &wrong_bus;
        if (fault == BOUND) dev->driver = true;
        if (fault == OTHER_FUNCTION) assert(ops->read(b, 1, 4, 2, &v));
        if (fault == UNSUPPORTED) assert(ops->read(b, 0, 0x90, 4, &v));
        if (fault == OVER_LIMIT) {
            while (image->reads < 512) assert(!ops->read(b, 0, 0, 4, &v));
            assert(ops->read(b, 0, 0, 4, &v));
        }
    }
    for (unsigned i = 0; i < count; i++) {
        struct root_request r = downstream ? ep_requests[i] : root_requests[i];
        if (test && i == index_fault) {
            if (fault == BAD_OFFSET) r.offset ^= 4;
            if (fault == BAD_WIDTH) r.width ^= 6;
            if (fault == BAD_VALUE) r.value ^= 1;
            if (fault == MISSING) continue;
        }
        if (ops->write(b, 0, r.offset, r.width, r.value)) {
            assert(shiba_root.failed && ops->read(b, 0, 0, 4, &v) && v == ~0U);
            break;
        }
        if (!expect_read(b, r.offset, r.width, expected[i])) break;
    }
    if (test && fault == EXTRA) ops->write(b, 0, 4, 2, 0);
    if (test && fault == EARLY_STOP) __pci_pme_active(dev, false);
    return dev;
}

static void pci_stop_root_bus(struct pci_bus *b)
{
    assert(b == &bus && locked && !stopped++ && shiba_root.stopping);
    if (fault == FAILED_CHILD) assert(!port.subordinate);
    if (fault == PENDING_PME || fault == ROOT_PME || fault == LINK_LOST) {
        assert(direct && stores == 34);
        injected = true;
        if (fault == ROOT_PME) live[0x44/4] |= PCI_PM_CTRL_PME_STATUS;
        if (fault == PENDING_PME) endpoint[0x4c/4] |= PCI_PM_CTRL_PME_STATUS;
    }
    if (fault == REVERSE_STOP) __pci_pme_active(&port, false);
    if (ep_scanned && fault != NO_EP_STOP) __pci_pme_active(&ep, false);
    if (fault != NO_FUNCTION && fault != NO_STOP && fault != REVERSE_STOP)
        __pci_pme_active(&port, false);
}

static void reset(void)
{
    static const u32 raw[64] = {
        0xa5a5144d, 0x00100000, 1, 0x10000, 4, [9] = 0x10001, [13] = 0x40,
        [15] = 0x1ff, [16] = 0xc9c35001, [17] = 8, [20] = 0x008a7005,
        [28] = 0x00420010, [35] = 0x00010000,
    };
    static const u32 cfg[64] = {
        0x444414e4, 0x00100000, 0x02800003, 0, 4, 0, 4, 0, 12,
        [0x2c/4] = 0x439814e4, [0x34/4] = 0x48, [0x3c/4] = 0x100,
        [0x48/4] = 0xfe035801, [0x4c/4] = 0x4108, [0x58/4] = 0x008a6805, [0x68/4] = 0x0038ac09,
        [0xac/4] = 0x00020010, [0xb0/4] = 0x10008f82, [0xb4/4] = 0x2c10, [0xb8/4] = 0x46f813,
        [0xbc/4] = 0x10110000, [0xd0/4] = 0x9081f, [0xd8/4] = 0xe,
    };
    live_reads = checks = fail_check = stores = routes = observed = 0;
    injected = false;
    corrupt_next = NULL;
    port = ep = (struct pci_dev){0};
    ep_samples = ep_failure = ep_change = 0;
    child_registered = ep_scanned = false;
    memcpy(endpoint, cfg, sizeof(endpoint));
    memcpy(original, cfg, sizeof(original));
    shiba_ep = (struct shiba_root_image){0};
    memcpy(live, raw, sizeof(live));
    memcpy(saved, raw, sizeof(saved));
    shiba_root = (struct shiba_root_image){0};
    samples = changes = errors = reports = locked = created = removed = stopped = freed = 0;
}

static void exercise(unsigned int mode, unsigned int index)
{
    reset();
    fault = mode;
    index_fault = index;
    assert(shiba_root_enumerate() == -ENODATA);
    if (combined) {
        live[6] = saved[6] = 0x10100;
        assert(!shiba_scan_capture(&regs) && ep_samples == 52 && checks == 2);
    } else {
        assert(!shiba_root_snapshot(live));
    }
    assert(samples == 58);
    int ret;
    if (online) {
        pci_lock_rescan_remove();
        ret = shiba_scan_locked(&regs, claiming);
        assert(locked && !shiba_live_io);
        if (mode == DECODE_PENDING)
            assert(ret == -EIO && regs.decode_pending && shiba_aperture.parent == &iomem_resource);
        else
            assert(!shiba_aperture.parent);
        pci_unlock_rescan_remove();
    } else {
        ret = shiba_root_enumerate();
        assert(!live_reads);
    }
    assert(!locked && !shiba_root.bus && !shiba_root.owner && !shiba_root.ready);
    assert(!shiba_ep.bus && !shiba_ep.owner && !shiba_ep.ready);
    assert(!!ret == !!mode);
    assert(reports == (!mode && !online));
    if (mode == LIVE_ERROR || mode == LIVE_DRIFT) assert(shiba_root.failed && live_reads == index);
    if (direct) {
        assert(!live_reads && !corrupt_next);
        assert(injected == (mode >= DROP));
        if (mode != STUCK_PAIR && mode != STUCK_PME && mode != LINK_LOST && mode != FOREIGN_BAR)
            assert(!shiba_config.depth);
        if (!mode) {
            assert(stores == 35 && shiba_config.stores[0] == 14);
            assert(shiba_config.stores[1] == 18 && shiba_config.undos == 3);
        }
        /* A new W1C status or foreign BAR value must survive cleanup.
         * With the route lost, no more CFG writes may be attempted.
         */
        if (mode == ROOT_PME) saved[0x44/4] |= PCI_PM_CTRL_PME_STATUS;
        if (mode == PENDING_PME) original[0x4c/4] |= PCI_PM_CTRL_PME_STATUS;
        if (mode == FOREIGN_BAR) original[0x10/4] = 0x100004;
        if (mode == LINK_LOST || mode == STUCK_PME) original[0x4c/4] = 0x4008;
        /* Both the PCI core's paired restore and an explicit undo
         * must stop after the initial store and one guarded retry.
         */
        if (mode == STUCK_PAIR) {
            original[0x10/4] = 0xffff0004;
            assert(stores == 21);
        }
        if (mode == STUCK_PME) assert(stores == 36);
    }
    assert(created == (mode != NO_HOST && mode != NO_APERTURE && mode != NO_WINDOW));
    assert(stopped == created && removed == created && freed == created);
    assert(!memcmp(live, saved, sizeof(saved)));
    assert(!memcmp(endpoint, original, sizeof(original)));
    assert(shiba_root_enumerate() == -ENODATA);
    if (mode != NO_HOST) {
        u32 v;
        assert(ops->read(&bus, 0, 4, 2, &v) && ops->write(&bus, 0, 0x44, 2, 0x8008));
        if (child_registered)
            assert(ops->read(&child, 0, 4, 2, &v) && ops->write(&child, 0, 0x4c, 2, 0xc008));
    }
    if (!mode) {
        assert(!errors && shiba_root.writes == 16);
        assert(shiba_root.removed && shiba_ep.removed == combined);
        if (combined) {
            assert(shiba_ep.writes == 19 && ep_scanned);
            if (!direct) original[0x4c/4] = 0x4008;
            assert(!memcmp(original, shiba_ep.words, sizeof(original)));
        }
        saved[2] = 0x06040001;
        if (!direct) saved[15] |= 2 << 16;
        if (!direct) saved[35] |= 0x10;
        assert(!memcmp(saved, shiba_root.words, sizeof(saved)));
    }
}

int main(void)
{
    for (unsigned i = 1; i <= 58; i++) {
        reset();
        changes = i;
        assert(shiba_root_snapshot(live) < 0 && !shiba_root.ready);
    }
    for (unsigned i = 1; i <= 2; i++) {
        reset();
        live[6] = 0x10100;
        fail_check = i;
        assert(shiba_scan_capture(&regs) == -EIO && checks == i && !ep_samples);
        assert(shiba_root_enumerate() == -ENODATA && !created);
    }
    reset();
    assert(shiba_scan_capture(&regs) == -ENODEV && checks == 1 && !ep_samples);
    assert(shiba_root_enumerate() == -ENODATA && !created);
    for (unsigned i = 1; i <= 52; i++) {
        reset();
        live[6] = 0x10100;
        assert(!shiba_root_capture(live, 0x10100));
        ep_failure = i;
        assert(shiba_ep_snapshot(endpoint, read_ep) == -EIO && !shiba_ep.ready && ep_samples == i);
        assert(shiba_root_enumerate() == -ENODATA);
        ep_samples = ep_failure = 0;
        ep_change = i;
        assert(shiba_ep_snapshot(endpoint, read_ep) == -EAGAIN && !shiba_ep.ready);
        assert(shiba_root_enumerate() == -ENODATA);
    }
    reset();
    live[6] = 0x10100;
    assert(!shiba_root_capture(live, 0x10100));
    endpoint[0x4c/4] |= 0x8000;
    assert(shiba_ep_snapshot(endpoint, read_ep) == -ENODEV && !shiba_ep.ready);
    assert(shiba_root_enumerate() == -ENODATA && !created);
    for (unsigned variant = 0; variant < 2; variant++) {
        combined = variant;
        unsigned limit = combined ? REVERSE_REMOVE : OVER_LIMIT;
        for (unsigned i = 0; i <= limit; i++) {
            unsigned writes = combined ? 18 : 15;
            unsigned cases = i >= BAD_OFFSET && i <= MISSING ? writes : 1;
            for (unsigned j = 0; j < cases; j++) exercise(i, j);
        }
    }
    reset();
    assert(!shiba_root_snapshot(live));
    pci_lock_rescan_remove();
    assert(shiba_scan_locked(&regs, claiming) == -ENODATA && !created && !shiba_live_io);
    pci_unlock_rescan_remove();
    combined = online = true;
    exercise(OK, 0);
    unsigned reads = live_reads;
    assert(shiba_root.reads == 24 && shiba_ep.reads == 23);
    assert(reads == shiba_root.reads + shiba_ep.reads);
    for (unsigned i = 1; i <= reads; i++) {
        exercise(LIVE_ERROR, i);
        exercise(LIVE_DRIFT, i);
    }
    exercise(NO_HOST, 0);
    exercise(FAILED_CHILD, 0);
    exercise(NO_EP, 0);
    claiming = true;
    exercise(OK, 0);
    exercise(NO_APERTURE, 0);
    exercise(NO_WINDOW, 0);
    exercise(NO_HOST, 0);
    exercise(FAILED_CHILD, 0);
    exercise(BAD_CLAIM, 0);
    exercise(LIVE_ERROR, reads);
    direct = true;
    exercise(OK, 0);
    unsigned all_routes = routes, all_samples = observed;
    assert(all_routes && all_samples);
    unsigned dropped = 0;
    for (unsigned i = 1; i <= 35; i++) {
        exercise(READBACK, i);
        /* The endpoint ROM and link control are already zero after
         * each write, so dropping those stores is indistinguishable.
         */
        if (i >= 31 && i <= 33) continue;
        exercise(DROP, i);
        dropped++;
    }
    for (unsigned i = 1; i <= all_routes; i++) exercise(ROUTE, i);
    for (unsigned i = 1; i <= all_samples; i++) exercise(SAMPLE_DRIFT, i);
    for (unsigned i = FOREIGN_BAR; i <= STUCK_PME; i++) exercise(i, 0);
    for (unsigned i = BAD_OFFSET; i <= MISSING; i++)
        for (unsigned j = 0; j < ARRAY_SIZE(ep_requests); j++) exercise(i, j);
    exercise(NO_HOST, 0);
    exercise(NO_CHILD, 0);
    exercise(BAD_CLAIM, 0);
    exercise(NO_EP_STOP, 0);
    exercise(REVERSE_STOP, 0);
    exercise(OK, 0);
    printf("Live config checked 35 stores, %u drops, 35 readbacks, %u route faults, %u MMIO faults, "
           "PME drift, foreign BAR, lost link and two stuck restores.\n", dropped, all_routes, all_samples);
    direct = false;
    /* An unresolved decoder leaves the static host aperture reserved
     * until reboot, even after both buses have been removed.
     */
    exercise(DECODE_PENDING, 0);
    assert(shiba_root.removed && shiba_ep.removed && !shiba_aperture.child);
    printf("Root and endpoint passed snapshot faults, 132 write mutations, %u live read faults and child-first teardown.\n",
           2 * reads);
    return 0;
}
