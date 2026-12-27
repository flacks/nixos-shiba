// SPDX-License-Identifier: GPL-2.0-only
/* Run the actual shadow configuration callbacks and teardown. The host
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
struct task_struct { int dummy; };
static struct task_struct owner, other, *current = &owner;
struct pci_host_bridge { int native_ltr; };
struct pci_bus { struct pci_host_bridge *bridge; unsigned bus_flags; };
struct pci_ops {
    int (*read)(struct pci_bus *, unsigned, int, int, u32 *);
    int (*write)(struct pci_bus *, unsigned, int, int, u32);
};
struct pci_dev {
    bool dev, driver, subordinate, config_rrs_sv, broken_intx_masking, pme_support;
    int vendor, device, class, revision, hdr_type, cfg_size, pcie_cap, pm_cap, msi_cap;
    int current_state;
    unsigned int len[7];
};
static struct pci_bus bus, wrong_bus;
static struct pci_dev port;
static struct pci_host_bridge host;
static struct pci_ops *ops;
static int errors, reports, locked, created, stopped, removed, freed;
static unsigned int fault, index_fault, changes, samples;
static u32 live[64], saved[64];
enum { OK, NO_HOST, NO_FUNCTION, BAD_OFFSET, BAD_WIDTH, BAD_VALUE, MISSING,
       WRONG_CLASS, BOUND, CHILD, UNREGISTERED, BAD_SIZE, BAD_PM, LINGER,
       EXTRA, NO_STOP, EARLY_STOP, OTHER_FUNCTION, UNSUPPORTED, OVER_LIMIT };

static u32 readl(void *addr)
{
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
    assert(locked && !parent && !number && !sysdata && !*resources);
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
    assert(locked && freed && domain == 7 && !number);
    return fault == LINGER ? &bus : NULL;
}
static void pci_remove_root_bus(struct pci_bus *b)
{
    assert(b == &bus && stopped && locked && !removed++);
    assert(ops->write(b, 0, 4, 2, 0) == PCIBIOS_SET_FAILED);
}
static void pci_free_host_bridge(struct pci_host_bridge *h)
{
    assert(h == &host && removed && locked && !freed++);
}
static void pci_stop_root_bus(struct pci_bus *);
static struct pci_dev *pci_scan_single_device(struct pci_bus *, int);
#include "shiba-wlan-root-scan.h"

static void pci_read_config_word(struct pci_dev *dev, int pos, u16 *value)
{
    u32 v;
    assert(dev == &port);
    ops->read(&bus, 0, pos, 2, &v);
    *value = v;
}
static void pci_write_config_word(struct pci_dev *dev, int pos, u16 value)
{
    assert(dev == &port);
    ops->write(&bus, 0, pos, 2, value);
}
#include "root-pme.h"

static struct pci_dev *pci_scan_single_device(struct pci_bus *b, int fn)
{
    u32 v;
    assert(locked && b == &bus && !fn && !host.native_ltr && b->bus_flags == 9);
    assert(shiba_root.owner == current && shiba_root.bus == b);
    current = &other;
    assert(ops->read(b, 0, 0, 4, &v) && v == ~0U);
    assert(ops->write(b, 0, 0x8c, 2, 0x10));
    current = &owner;
    assert(ops->read(&wrong_bus, 0, 0, 4, &v) && !shiba_root.failed);
    if (fault == NO_FUNCTION) return NULL;
    assert(!ops->read(b, 0, 0, 4, &v) && v == 0xa5a5144d);
    assert(!ops->read(b, 0, 8, 4, &v) && v == 0x06040001);
    assert(!ops->read(b, 0, 0xb, 1, &v) && v == 6);
    assert(!ops->read(b, 0, 6, 2, &v) && v == 0x10);
    if (fault == OTHER_FUNCTION) assert(ops->read(b, 1, 4, 2, &v));
    if (fault == UNSUPPORTED) assert(ops->read(b, 0, 0x90, 4, &v));
    if (fault == OVER_LIMIT) {
        while (shiba_root.reads < 512) assert(!ops->read(b, 0, 0, 4, &v));
        assert(ops->read(b, 0, 0, 4, &v));
    }
    port = (struct pci_dev){
        .dev = fault != UNREGISTERED, .driver = fault == BOUND, .subordinate = fault == CHILD,
        .vendor = 0x144d, .device = 0xa5a5, .class = fault == WRONG_CLASS ? 0 : 0x060400,
        .revision = 1, .hdr_type = 1, .cfg_size = 256, .pcie_cap = 0x70,
        .pm_cap = 0x40, .msi_cap = 0x50, .config_rrs_sv = true, .pme_support = true,
        .current_state = fault == BAD_PM, .len = {fault == BAD_SIZE ? 0 : 0x100000, [6] = 0x10000},
    };
    static const u32 results[] = {
        0x10, 0x400, 0, 0xfff00004, 4, ~0U, 0, 0xffff0000, 0, 0xe0f0, 0, ~0U, 0, 2, 8
    };
    for (unsigned i = 0; i < ARRAY_SIZE(root_requests); i++) {
        struct root_request r = root_requests[i];
        if (i == index_fault) {
            if (fault == BAD_OFFSET) r.offset ^= 4;
            if (fault == BAD_WIDTH) r.width ^= 6;
            if (fault == BAD_VALUE) r.value ^= 1;
            if (fault == MISSING) continue;
        }
        if (ops->write(b, 0, r.offset, r.width, r.value)) {
            assert(shiba_root.failed && ops->read(b, 0, 0, 4, &v) && v == ~0U);
            break;
        }
        assert(!ops->read(b, 0, r.offset, r.width, &v) && v == results[i]);
    }
    if (fault == EXTRA) ops->write(b, 0, 4, 2, 0);
    if (fault == EARLY_STOP) __pci_pme_active(&port, false);
    return &port;
}

static void pci_stop_root_bus(struct pci_bus *b)
{
    assert(b == &bus && locked && !stopped++ && shiba_root.stopping);
    if (fault != NO_FUNCTION && fault != NO_STOP) __pci_pme_active(&port, false);
}

static void reset(void)
{
    static const u32 raw[64] = {
        0xa5a5144d, 0x00100000, 1, 0x10000, 4, [9] = 0x10001, [13] = 0x40,
        [15] = 0x1ff, [16] = 0xc9c35001, [17] = 8, [20] = 0x008a7005,
        [28] = 0x00420010, [35] = 0x00010000,
    };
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
    assert(!shiba_root_snapshot(live) && samples == 58);
    int ret = shiba_root_enumerate();
    assert(!locked && !shiba_root.bus && !shiba_root.owner && !shiba_root.ready);
    assert(!!ret == !!mode && reports == !mode);
    assert(created == (mode != NO_HOST) && stopped == created && removed == created && freed == created);
    assert(!memcmp(live, saved, sizeof(saved)));
    assert(shiba_root_enumerate() == -ENODATA);
    if (mode != NO_HOST) {
        u32 v;
        assert(ops->read(&bus, 0, 4, 2, &v) && ops->write(&bus, 0, 0x44, 2, 0x8008));
    }
    if (!mode) {
        assert(!errors && shiba_root.writes == 16);
        saved[2] = 0x06040001;
        saved[15] |= 2 << 16;
        saved[35] |= 0x10;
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
    for (unsigned i = 0; i <= OVER_LIMIT; i++) {
        if (i >= BAD_OFFSET && i <= MISSING)
            for (unsigned j = 0; j < 15; j++) exercise(i, j);
        else
            exercise(i, 0);
    }
    puts("Root scan passed snapshot faults, 60 write mutations, registration and teardown checks.");
    return 0;
}
