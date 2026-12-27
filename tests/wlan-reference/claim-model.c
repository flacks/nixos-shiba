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

    assert((shiba_claim_layout(&port, &ep) == 0) == success);
    assert(attempts == expected && !held && released == expected - !!conflict);
    assert(!memcmp(port.resource, saved_port.resource, sizeof(port.resource)));
    assert(!memcmp(ep.resource, saved_ep.resource, sizeof(ep.resource)));
    assert(!memcmp(&shiba_aperture, &saved_aperture, sizeof(shiba_aperture)));
    assert(!other.child);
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
        assert(shiba_claim_layout(&port, &ep) == -EIO);
        assert(attempts == 4 && held == stuck && released == 4 - stuck);
        assert(entry(i)->parent == (i ? entry(0) : &shiba_aperture));
        assert(entry(i)->start == starts[i]);
    }
    puts("PCI layout, conflict unwind and reverse release checks passed.");
    return 0;
}
