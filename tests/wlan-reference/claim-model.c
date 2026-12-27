// SPDX-License-Identifier: GPL-2.0-only
/* Run the Shiba layout against the target PCI and resource tree code. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <linux/pci_regs.h>

typedef uint32_t u32;
typedef uint64_t resource_size_t;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define pci_info(dev, fmt, name, ...) ((void)(name))
#define pci_dbg(dev, fmt, name, ...) ((void)(name))
#define pci_resource_name(dev, index) ((dev)->resource[index].name)

#include "pci-claim.h"

struct pci_bus {
    struct resource *host, *resource[PCI_BRIDGE_RESOURCE_NUM];
};
struct pci_dev {
    struct resource resource[PCI_NUM_RESOURCES];
    struct pci_bus *bus, *subordinate;
    bool non_mappable_bars;
};
static struct resource *pci_find_parent_resource(const struct pci_dev *, struct resource *);
static struct resource *request_resource_conflict(struct resource *, struct resource *);
static int release_resource(struct resource *);
#include "pci-claim-core.h"

static struct resource iomem_resource;
#include "shiba-wlan-claim.h"

static struct pci_bus root, child;
static struct pci_dev port, ep;
static struct resource other;
static bool extra_bar;
static const int order[] = { PCI_BRIDGE_MEM_WINDOW, 2, 0, 4 };
static const u32 starts[] = { 0x60000000, 0x60000000, 0x60400000, 0x60500000 };
static const u32 lengths[] = { 0x600000, 0x400000, 0x10000, 0x100000 };
static unsigned int attempts, held, released, conflict, wrong_parent, stuck;

/* The real BAR programming and restore code runs under all four claims. */
#define __iomem
#define pr_err(...) ((void)0)
struct shiba_train_trace {
    u32 header[12], masks[6], caps[4];
    unsigned int nr_caps;
};
struct shiba_phy_io {
    void *cfg;
    bool claim_test, live_scan_test, match_test, layout_test, decode_test;
    bool decode_pending, bridge_decode, assign_test;
    const struct shiba_train_trace *match_trace;
};
struct shiba_route { bool endpoint_decode; };
static struct shiba_phy_io regs;
static struct shiba_train_trace trace;
static const u32 initial[12] = {
    0x444414e4, 0x100000, 0x02800003, 0, 4, 0, 4, 0, 12, 0, 0x439814e4, 0x48,
};
static u32 cfg[ARRAY_SIZE(initial)];
static unsigned int writes, reads, loaded, bad_read, dropped, changed, bad_size;
static unsigned int stale, command_mask;
static bool unexpected_idle;

static int shiba_cfg_check(struct shiba_phy_io *io, bool live, bool enabled)
{
    assert(io == &regs && live && enabled && held == 4 && !released);
    assert(regs.match_test && !regs.decode_pending && !regs.bridge_decode);
    return 0;
}
#define shiba_bridge_window(io, t) (assert(0), -EIO)
#define shiba_atu_check(io, layout) (assert(0), -EIO)

static int shiba_cfg_readback(struct shiba_phy_io *io, u32 off, u32 *word,
                              struct shiba_route *layout)
{
    assert(!layout && !shiba_cfg_check(io, true, true));
    assert(off == PCI_VENDOR_ID || off == PCI_COMMAND ||
           (!(off % 4) && off >= PCI_BASE_ADDRESS_0 && off <= PCI_BASE_ADDRESS_5));
    if (unexpected_idle && reads == 32) {
        /* BAR4 reverted on its own between verification and undo. */
        assert(loaded == 3 && writes == 3);
        cfg[8] = initial[8];
        loaded--;
    }
    *word = cfg[off / 4];
    if (++reads == bad_read)
        *word ^= off == PCI_COMMAND ? command_mask : 1;
    return 0;
}

static void writel(u32 value, void *addr)
{
    static const u32 targets[] = {0x60400004, 0x60000004, 0x6050000c};
    bool assign = value > 0xf;
    unsigned int i = assign ? loaded : loaded - 1;

    assert(i < 3 && addr == &cfg[4 + 2 * i] && held == 4 && !released);
    assert(value == (assign ? targets[i] : initial[4 + 2 * i]));
    assert(!cfg[5 + 2 * i] && !(cfg[1] & 0xffff));
    assert(pci_resource_start(&ep, 2 * i) == (targets[i] & PCI_BASE_ADDRESS_MEM_MASK));
    if (++writes != dropped) {
        *(u32 *)addr = value;
        if (assign)
            loaded++;
        else
            loaded--;
    }
}
#include "pci-match.h"

static struct resource *entry(unsigned int i)
{
    return pci_resource_n(i ? &ep : &port, order[i]);
}

/* Each bus in this test has exactly one memory window. */
static struct resource *pci_find_parent_resource(const struct pci_dev *dev, struct resource *r)
{
    struct resource *parent = dev->bus->host ?: dev->bus->resource[1];

    return parent && resource_contains(parent, r) ? parent : NULL;
}

static struct resource *request_resource_conflict(struct resource *parent, struct resource *r)
{
    unsigned int i = attempts++;

    assert(i < ARRAY_SIZE(order) && i == held);
    assert(parent == (i ? entry(0) : &shiba_aperture));
    assert(r == entry(i) && r->start == starts[i] && resource_size(r) == lengths[i]);
    assert(!r->parent && !r->sibling && !r->child);
    if (!i)
        assert(r->flags == (IORESOURCE_MEM | IORESOURCE_WINDOW));
    if (attempts == conflict) {
        /* Model a competing request arriving after the parent lookup. */
        struct resource rival = *r;
        assert(!__request_resource(parent, &rival));
        assert(__request_resource(parent, r) == &rival);
        assert(!__release_resource(&rival, true));
        return &other;
    }
    assert(!__request_resource(attempts == wrong_parent ? &other : parent, r));
    if (attempts == changed)
        r->start++;
    if (attempts == bad_size)
        r->end--;
    if (stale && i == 3) {
        /* An earlier BAR now differs by 4 GiB, with identical low bits. */
        entry(stale)->start += 1ULL << 32;
        entry(stale)->end += 1ULL << 32;
    }
    if (extra_bar && i == 3) {
        /* A non-conflicting BAR in the gap must fail the hierarchy check. */
        other.start = 0x60410000;
        other.end = 0x6041ffff;
        assert(!__request_resource(parent, &other));
    }
    held++;
    return NULL;
}

static int release_resource(struct resource *r)
{
    assert(held && r == entry(held - 1) && !r->child);
    assert(!loaded && !memcmp(cfg, initial, sizeof(cfg)));
    if (extra_bar && held == 4)
        assert(!__release_resource(&other, true));
    if (held == stuck)
        return -EBUSY;
    assert(!__release_resource(r, true));
    held--;
    released++;
    return 0;
}

static void reset(void)
{
    reads = writes = loaded = bad_read = dropped = changed = bad_size = 0;
    stale = 0;
    command_mask = PCI_COMMAND_MEMORY;
    unexpected_idle = false;
    memcpy(cfg, initial, sizeof(cfg));
    memcpy(trace.header, initial, sizeof(initial));
    memcpy(trace.caps, shiba_known_caps, sizeof(trace.caps));
    trace.nr_caps = ARRAY_SIZE(trace.caps);
    regs = (struct shiba_phy_io){
        .cfg = cfg, .claim_test = true, .live_scan_test = true, .match_trace = &trace,
    };
    extra_bar = false;
    attempts = held = released = conflict = wrong_parent = stuck = 0;
    iomem_resource = (struct resource){ .end = UINT64_MAX, .flags = IORESOURCE_MEM };
    other = iomem_resource;
    shiba_aperture.parent = shiba_aperture.child = shiba_aperture.sibling = NULL;
    assert(shiba_aperture.start == starts[0] && resource_size(&shiba_aperture) == lengths[0]);
    assert(shiba_aperture.flags == (IORESOURCE_MEM | IORESOURCE_BUSY | IORESOURCE_EXCLUSIVE));
    assert(!__request_resource(&iomem_resource, &shiba_aperture));
    root = (struct pci_bus){ .host = &shiba_aperture };
    port = (struct pci_dev){ .bus = &root, .subordinate = &child };
    child = (struct pci_bus){ .resource[1] = entry(0) };
    ep = (struct pci_dev){ .bus = &child, .non_mappable_bars = true };
    entry(0)->name = "child";
    for (unsigned int i = 1; i < ARRAY_SIZE(order); i++) {
        *entry(i) = (struct resource){
            .name = "ep", .end = lengths[i] - 1,
            .flags = IORESOURCE_MEM | IORESOURCE_MEM_64 | IORESOURCE_SIZEALIGN |
                     PCI_BASE_ADDRESS_MEM_TYPE_64,
        };
        if (order[i] == 4)
            entry(i)->flags |= IORESOURCE_PREFETCH | PCI_BASE_ADDRESS_MEM_PREFETCH;
    }
}

static void check(bool success, unsigned int expected)
{
    struct pci_dev saved_port = port, saved_ep = ep;
    struct resource saved_aperture = shiba_aperture;

    assert((shiba_claim_layout(&port, &ep, &regs) == 0) == success);
    assert(attempts == expected && !held && released == expected - !!conflict);
    assert(!memcmp(port.resource, saved_port.resource, sizeof(port.resource)));
    assert(!memcmp(ep.resource, saved_ep.resource, sizeof(ep.resource)));
    assert(!memcmp(&shiba_aperture, &saved_aperture, sizeof(shiba_aperture)));
    assert(!other.child);
    if (!bad_read && !dropped && !unexpected_idle && !(success && regs.match_test))
        assert(!writes && !reads);
}

int main(void)
{
    reset(); check(true, 4);
    reset(); ep.non_mappable_bars = false; check(false, 0);
    reset(); child.resource[1] = &other; check(false, 0);
    reset(); port.subordinate = &root; check(false, 0);
    reset(); root.host = &other; check(false, 0);
    reset(); root.host = NULL; check(false, 0);
    reset(); extra_bar = true; check(false, 4);
    reset(); shiba_aperture.child = &other; check(false, 0);
    reset(); shiba_aperture.parent = NULL; check(false, 0);
    reset(); entry(0)->flags = IORESOURCE_MEM; check(false, 0);
    reset(); entry(0)->end = 1; check(false, 0);
    for (unsigned int i = 1; i < ARRAY_SIZE(order); i++) {
        reset(); entry(i)->flags |= IORESOURCE_UNSET; check(true, 4);
        reset(); entry(i)->start++; entry(i)->end++; check(false, i);
        reset(); entry(i)->end--; check(false, i);
        reset(); entry(i)->flags ^= IORESOURCE_PREFETCH; check(false, i);
        reset(); entry(i)->flags &= ~IORESOURCE_MEM; check(false, i);
        reset(); entry(i)->flags &= ~IORESOURCE_MEM_64; check(false, i);
        reset(); entry(i)->flags |= IORESOURCE_DISABLED; check(false, i);
        reset(); entry(i)->flags |= IORESOURCE_WINDOW; check(false, i);
        reset(); entry(i)->flags |= IORESOURCE_BUSY; check(false, i);
    }
    for (unsigned int i = 0; i < ARRAY_SIZE(order); i++) {
        reset(); entry(i)->parent = &other; check(false, i);
        reset(); entry(i)->sibling = &other; check(false, i);
        reset(); entry(i)->child = &other; check(false, i);
        reset(); conflict = i + 1; check(false, i + 1);
        reset(); wrong_parent = i + 1; check(false, i + 1);
        reset(); stuck = i + 1;
        assert(shiba_claim_layout(&port, &ep, &regs) == -EIO);
        assert(attempts == 4 && held == stuck && released == 4 - stuck);
        assert(entry(i)->parent == (i ? entry(0) : &shiba_aperture));
        assert(entry(i)->start == starts[i]);
    }
    puts("PCI layout, conflict unwind and reverse release checks passed.");

    reset(); regs.match_test = true; check(true, 4);
    assert(reads == 80 && writes == 6);
    for (unsigned int i = 1; i <= 80; i++) {
        reset(); regs.match_test = true; bad_read = i; check(false, 4);
        assert(reads >= bad_read);
    }
    for (unsigned int i = 8; i <= 80; i += 8) {
        reset(); regs.match_test = true; bad_read = i; command_mask = PCI_COMMAND_MASTER;
        check(false, 4);
    }
    for (unsigned int i = 1; i <= 6; i++) {
        reset(); regs.match_test = true; dropped = i; check(false, 4);
        assert(writes >= dropped);
    }
    reset(); regs.match_test = true; unexpected_idle = true; check(false, 4);
    assert(writes == 5);
    reset(); regs.match_test = true; regs.match_trace = NULL; check(false, 4);
    reset(); regs.match_test = true; trace.caps[1] ^= 1; check(false, 4);
    for (unsigned int i = 4; i < 10; i++) {
        reset(); regs.match_test = true; trace.header[i] ^= 1; check(false, 4);
    }
    for (unsigned int i = 1; i <= 4; i++) {
        reset(); regs.match_test = true; conflict = i; check(false, i);
        reset(); regs.match_test = true; bad_size = i; check(false, i);
        reset(); regs.match_test = true; changed = i; check(false, i);
    }
    for (unsigned int i = 1; i <= 2; i++) {
        reset(); regs.match_test = true; stale = i; check(false, 4);
    }
    reset(); regs.match_test = true; extra_bar = true; check(false, 4);
    reset(); regs.match_test = true; regs.claim_test = false; check(false, 4);
    reset(); regs.match_test = true; regs.live_scan_test = false; check(false, 4);
    reset(); regs.match_test = true; regs.assign_test = true; check(false, 4);
    reset(); regs.match_test = true; regs.layout_test = true; check(false, 4);
    reset(); regs.match_test = true; regs.decode_test = true; check(false, 4);
    reset(); regs.match_test = true; regs.decode_pending = true; check(false, 4);
    reset(); regs.match_test = true; regs.bridge_decode = true; check(false, 4);
    puts("PCI BAR match checked 90 read faults, six dropped writes and strict restore before release.");

    return 0;
}
