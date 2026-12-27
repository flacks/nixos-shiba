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
#define BIT(n) (1u << (n))
#define __iomem
#define pr_err(...) ((void)0)
struct shiba_train_trace {
    u32 header[12], masks[6], caps[4];
    u32 selector[2], rom[2], extcfg[2];
    unsigned int nr_caps;
};
struct shiba_pci_probe {
    struct pci_bus bus[2];
};
struct shiba_phy_io {
    void *cfg, *bridge, *outbound, *elbi, *bar0;
    bool owned_layout_test, owned_decode_test, owned_chipid_test, clkreq, chipid_test;
    bool erom_test, oobr_test, coreinfo_test, oobr_cores_test, rom_test, extcfg_test;
    u32 retained, chipid, erom2, oobr_cap, bar0_page;
    bool claim_test, live_scan_test, match_test, layout_test, decode_test;
    bool decode_pending, bridge_decode, assign_test;
    struct shiba_train_trace *match_trace;
    struct shiba_pci_probe *pci;
};
static u32 bridge[0x8c0 / 4], outbound[0x41c / 4];
static struct shiba_phy_io regs;
static struct shiba_train_trace trace;
static struct shiba_pci_probe pci;
static const u32 initial[12] = {
    0x444414e4, 0x100000, 0x02800003, 0, 4, 0, 4, 0, 12, 0, 0x439814e4, 0x48,
};
enum { WIN = 0x80 / 4, SPROM = 0x88 / 4 };
static u32 cfg[SPROM + 1];
static unsigned int writes, reads, loaded, bad_read, dropped, changed, bad_size;
static unsigned int stale, command_mask;
static unsigned int window_writes, drop_window, stale_window, layout_reads;
static bool unexpected_idle;
static unsigned int command_writes, drop_command, bridge_reads, bad_bridge;
static unsigned int stop_failure;
static u32 ep_states[5], root_states[5];
static bool map_failed;
static u32 bar0_word;
static unsigned int maps, unmaps, bar_reads, page_writes, drop_page, page_checks;
static unsigned int bridge_before_bar;

static int shiba_cfg_check(struct shiba_phy_io *io, bool live, bool enabled)
{
    assert(io == &regs && live && enabled && held == 4 && !released);
    assert(regs.match_test);
    assert(regs.chipid_test == !!regs.bar0);
    if (regs.bar0)
        assert(regs.owned_chipid_test && regs.bar0 == &bar0_word && maps == 1 && !unmaps);
    assert(!regs.decode_pending || (regs.owned_decode_test && regs.decode_test && loaded == 3));
    assert(!regs.bridge_decode || regs.decode_pending);
    return 0;
}

/* The bridge and ATU1 must only be accessed inside the full live layout. */
static void check_owner(void)
{
    assert(!shiba_cfg_check(&regs, true, true));
    assert(regs.owned_layout_test && regs.layout_test && loaded == 3);
    assert(regs.decode_test == regs.owned_decode_test);
    assert(!(bridge[PCI_COMMAND / 4] & 0xffff & ~PCI_COMMAND_MEMORY));
    assert(!(cfg[1] & 0xffff & ~PCI_COMMAND_MEMORY));
    if (!regs.decode_pending)
        assert(!(bridge[PCI_COMMAND / 4] & 0xffff) && !(cfg[1] & 0xffff));
}

static u32 readl(const void *addr)
{
    check_owner();
    if (addr == &bar0_word) {
        assert(regs.chipid_test && regs.decode_pending && regs.bridge_decode);
        assert(!bar_reads && page_checks == 3 && page_writes == 1);
        assert(cfg[WIN] == 0x18000000 && cfg[SPROM] == 0x80080);
        assert(cfg[1] == 0x100002 && bridge[PCI_COMMAND / 4] == 0x100002);
        assert(writes == 3 && window_writes == 5 && command_writes == 2);
        assert(outbound[0x204 / 4] == BIT(31) && bridge[PCI_MEMORY_BASE / 4] == 0x60506000);
        assert(reads == 81); /* 8 + 7 + 7 preflight, 56 layout, three page checks */
        bridge_before_bar = bridge_reads;
        bar_reads++;
    }
    if (addr == &bridge[PCI_COMMAND / 4] && ++bridge_reads == bad_bridge)
        return *(const u32 *)addr ^ PCI_COMMAND_MASTER;
    return *(const u32 *)addr;
}

static bool shiba_bridge_matches(struct shiba_phy_io *, u32, u32, u32);
static int shiba_cfg_guard(struct shiba_phy_io *io, bool live, bool enabled, u32 mem)
{
    assert(!shiba_cfg_check(io, live, enabled));
    check_owner();
    return shiba_bridge_matches(io, 0x10100, BIT(31), mem) ? 0 : -EBUSY;
}

#define usleep_range(lo, hi) ((void)0)
#define shiba_pma_setting_check(io, enable) (assert(0), -EIO)
#define shiba_coreinfo_read(...) (assert(0), -EIO)
#define shiba_oobr_read(...) (assert(0), -EIO)
#define shiba_oobr_cores_read(...) (assert(0), -EIO)
#define shiba_erom_pointer(...) (assert(0), -EIO)
#define shiba_release_active(io, enabled) shiba_cfg_check(io, true, enabled)
static int shiba_atu_check(struct shiba_phy_io *, struct shiba_route *);
static void windows_idle(void);

static void *ioremap(resource_size_t start, size_t size)
{
    assert(!shiba_cfg_check(&regs, true, true));
    assert(regs.owned_chipid_test && reads == 15 && !maps && !writes);
    assert(start == 0x60400000 && start == pci_resource_start(&ep, 0) && size == 4);
    assert(trace.selector[0] == 0x18001000 && trace.selector[1] == 0x80080);
    maps++;
    return map_failed ? NULL : &bar0_word;
}

static void iounmap(void *addr)
{
    assert(held == 4 && !released && maps == 1 && !unmaps && !map_failed);
    assert(addr == &bar0_word && !regs.chipid_test);
    assert(regs.decode_pending == !!stop_failure);
    assert(cfg[WIN] == (stop_failure ? 0x18000000 : 0x18001000));
    unmaps++;
}

/* Inject faults at the private CFG0 bus boundary. Use the real readback,
 * page and route checks, including on a failed or dropped transaction.
 */
static int shiba_pci_load(struct pci_bus *bus, u32 off, int width, u32 *word)
{
    assert(bus == &pci.bus[1] && width == 4);
    assert(!shiba_cfg_check(&regs, true, true));
    if (outbound[0x204 / 4] == BIT(31)) {
        check_owner();
        assert(bridge[PCI_MEMORY_BASE / 4] == 0x60506000);
        assert(outbound[0x204 / 4] == BIT(31) && outbound[0x208 / 4] == 0x60000000 &&
               outbound[0x210 / 4] == 0x605fffff && outbound[0x214 / 4] == 0x60000000);
        if (off == 0x80 || off == 0x88 || (command_writes == 2 && page_checks % 3)) {
            static const u32 sequence[] = { 0x80, 0x88, PCI_COMMAND };
            assert(regs.chipid_test && page_checks < 6 && off == sequence[page_checks % 3]);
            assert(command_writes == 2 && bar_reads == page_checks / 3);
            page_checks++;
        } else {
            if (off == PCI_COMMAND && layout_reads / 8 < ARRAY_SIZE(ep_states)) {
                ep_states[layout_reads / 8] = cfg[1] & 0xffff;
                root_states[layout_reads / 8] = bridge[PCI_COMMAND / 4] & 0xffff;
            }
            layout_reads++;
        }
    }
    assert(off == PCI_VENDOR_ID || off == PCI_COMMAND ||
           (regs.owned_chipid_test && (off == 0x80 || off == 0x88)) ||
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

/* Command writes must never touch status, bus master or the BAR aperture.
 * Open the endpoint before the bridge and close them in reverse order.
 */
static void writew(uint16_t value, void *addr)
{
    bool root_port = addr == &bridge[PCI_COMMAND / 4];
    u32 *word = addr;

    check_owner();
    assert(regs.decode_pending && regs.owned_decode_test);
    assert(bridge[PCI_MEMORY_BASE / 4] == 0x60506000 && outbound[0x204 / 4] == BIT(31));
    assert(root_port || addr == &cfg[1]);
    assert(value == 0 || value == PCI_COMMAND_MEMORY);
    assert(*word == (value ? 0x100000 : 0x100002));
    if (root_port)
        assert(cfg[1] == 0x100002);
    else
        assert(bridge[PCI_COMMAND / 4] == 0x100000);
    if (++command_writes == drop_command ||
        (!value && stop_failure == (root_port ? 1u : 2u)))
        return;
    *word = (*word & 0xffff0000) | value;
}

static void writel(u32 value, void *addr)
{
    static const u32 targets[] = {0x60400004, 0x60000004, 0x6050000c};
    bool assign = value > 0xf;
    unsigned int i = assign ? loaded : loaded - 1;

    if (addr == &bridge[PCI_MEMORY_BASE / 4] || addr == &outbound[0x204 / 4] ||
        addr == &outbound[0x208 / 4] || addr == &outbound[0x210 / 4] ||
        addr == &outbound[0x214 / 4]) {
        check_owner();
        if (regs.decode_pending)
            assert(addr == &outbound[0x204 / 4] && !value && stop_failure);
        if (addr == &outbound[0x204 / 4])
            assert(!value || value == BIT(31));
        else
            assert(!outbound[0x204 / 4]);
        if (++window_writes != drop_window)
            *(u32 *)addr = value;
        return;
    }
    windows_idle();
    assert(!regs.decode_pending && !regs.bridge_decode);
    if (addr == &cfg[WIN]) {
        assert(!shiba_cfg_check(&regs, true, true));
        assert(regs.chipid_test && !loaded && !memcmp(cfg, initial, sizeof(initial)));
        assert(bridge[PCI_COMMAND / 4] == 0x100000 && cfg[SPROM] == 0x80080);
        assert(value == (page_writes ? 0x18001000 : 0x18000000));
        assert(cfg[WIN] == (page_writes ? 0x18000000 : 0x18001000));
        if (++page_writes != drop_page)
            cfg[WIN] = value;
        return;
    }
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

static void windows_idle(void)
{
    assert(!memcmp(&bridge[PCI_MEMORY_BASE / 4], shiba_route_idle.mem, sizeof(shiba_route_idle.mem)));
    assert(!memcmp(outbound, shiba_cfg_live, sizeof(shiba_cfg_live)));
    assert(!memcmp(&outbound[0x200 / 4], shiba_cfg_idle, sizeof(shiba_cfg_idle)));
    assert(!memcmp(&outbound[0x400 / 4], shiba_cfg_idle, sizeof(shiba_cfg_idle)));
}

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
    if (i == 3) {
        /* The parent can change after its original claim was checked. */
        if (stale_window == 1)
            entry(0)->start += 1ULL << 32;
        if (stale_window == 2)
            entry(0)->end--;
        if (stale_window == 3)
            entry(0)->flags ^= IORESOURCE_WINDOW;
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
    assert(unmaps == (map_failed ? 0 : maps));
    if (stop_failure) {
        /* A double fault cancels translation but leaves address words
         * untouched. The scan model checks the outer aperture remains.
         */
        assert(regs.decode_pending && !outbound[0x204 / 4] && loaded == 3);
        assert(bridge[PCI_MEMORY_BASE / 4] == 0x60506000);
        /* An open bridge also forces a second ATU disable attempt. */
        assert(window_writes == (stop_failure == 1 ? 7u : 6u));
        assert(cfg[1] == 0x100002 && writes == 3);
        assert(bridge[PCI_COMMAND / 4] == (stop_failure == 1 ? 0x100002 : 0x100000));
    } else {
        windows_idle();
        assert(!loaded && !memcmp(cfg, initial, sizeof(initial)));
        assert(bridge[PCI_COMMAND / 4] == 0x100000);
    }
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
    maps = unmaps = bar_reads = page_writes = drop_page = page_checks = 0;
    bar0_word = 0x60034398;
    map_failed = false;
    reads = writes = loaded = bad_read = dropped = changed = bad_size = 0;
    window_writes = drop_window = stale_window = layout_reads = 0;
    stale = 0;
    command_writes = drop_command = bridge_reads = bad_bridge = stop_failure = 0;
    memset(ep_states, 0xff, sizeof(ep_states));
    memset(root_states, 0xff, sizeof(root_states));
    bridge[PCI_CACHE_LINE_SIZE / 4] = 0x10000;
    bridge[PCI_PRIMARY_BUS / 4] = SHIBA_CFG_BUSES;
    bridge[PCI_INTERRUPT_LINE / 4] = 0x1ff;
    memcpy(&bridge[PCI_MEMORY_BASE / 4], shiba_route_idle.mem, sizeof(shiba_route_idle.mem));
    bridge[PCI_COMMAND / 4] = 0x100000;
    memcpy(outbound, shiba_cfg_live, sizeof(shiba_cfg_live));
    memcpy(&outbound[0x200 / 4], shiba_cfg_idle, sizeof(shiba_cfg_idle));
    memcpy(&outbound[0x400 / 4], shiba_cfg_idle, sizeof(shiba_cfg_idle));
    command_mask = PCI_COMMAND_MEMORY;
    unexpected_idle = false;
    memcpy(cfg, initial, sizeof(initial));
    cfg[WIN] = 0x18001000;
    cfg[SPROM] = 0x80080;
    memset(&trace, 0, sizeof(trace));
    memcpy(trace.header, initial, sizeof(initial));
    memcpy(trace.caps, shiba_known_caps, sizeof(trace.caps));
    trace.nr_caps = ARRAY_SIZE(trace.caps);
    regs = (struct shiba_phy_io){
        .bridge = bridge, .outbound = outbound, .clkreq = true, .retained = BIT(10),
        .cfg = cfg, .claim_test = true, .live_scan_test = true, .match_trace = &trace,
        .pci = &pci,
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
    bool saved_layout = regs.layout_test, saved_decode = regs.decode_test;
    bool saved_chipid = regs.chipid_test;
    void *saved_bar = regs.bar0;
    u32 saved_page = cfg[WIN], saved_sprom = cfg[SPROM];
    struct pci_dev saved_port = port, saved_ep = ep;
    struct resource saved_aperture = shiba_aperture;

    assert((shiba_claim_layout(&port, &ep, &regs) == 0) == success);
    assert(attempts == expected && !held && released == expected - !!conflict);
    assert(!memcmp(port.resource, saved_port.resource, sizeof(port.resource)));
    assert(!memcmp(ep.resource, saved_ep.resource, sizeof(ep.resource)));
    assert(!memcmp(&shiba_aperture, &saved_aperture, sizeof(shiba_aperture)));
    assert(!other.child);
    assert(saved_layout == regs.layout_test && saved_decode == regs.decode_test);
    assert(saved_chipid == regs.chipid_test && saved_bar == regs.bar0);
    assert(cfg[SPROM] == saved_sprom);
    assert(cfg[WIN] == (regs.owned_chipid_test && stop_failure ? 0x18000000 : saved_page));
    if (!regs.owned_chipid_test)
        assert(!maps && !bar_reads && !page_writes);
    if (regs.owned_chipid_test && !unmaps)
        assert(!page_writes && !bar_reads && !command_writes && !window_writes && !writes);
    if (!regs.owned_decode_test)
        assert(!command_writes);
    if (!regs.owned_layout_test)
        assert(!window_writes && !layout_reads);
    if (!regs.owned_chipid_test && !bad_read && !dropped && !drop_window && !unexpected_idle &&
        !bad_bridge && !drop_command && !stop_failure && !(success && regs.match_test))
        assert(!writes && !reads && !window_writes);
}

static void reset_owned(void)
{
    reset();
    regs.match_test = regs.owned_layout_test = true;
}

static void reset_decode(void)
{
    reset_owned();
    regs.owned_decode_test = true;
}

static void reset_chipid(void)
{
    reset_decode();
    regs.owned_chipid_test = true;
}

static void before_mapping(unsigned int expected)
{
    check(false, expected);
    assert(!maps);
}

static void test_chipid(void)
{
    const u32 wrong_ids[] = {0, ~0U, 0x60034399, 0x60044398, 0x60134398, 0x10034398};

    reset_chipid(); check(true, 4);
    assert(maps == 1 && unmaps == 1 && bar_reads == 1 && regs.chipid == 0x60034398);
    assert(page_writes == 2 && page_checks == 6);
    assert(writes == 6 && window_writes == 10 && command_writes == 4);
    assert(reads == 163 && layout_reads == 40 && bridge_reads == 149);
    assert(!memcmp(ep_states, (u32[]){0, 2, 2, 2, 0}, sizeof(ep_states)));
    assert(!memcmp(root_states, (u32[]){0, 0, 2, 0, 0}, sizeof(root_states)));
    unsigned int cfg_count = reads, dbi_count = bridge_reads, before_bar = bridge_before_bar;

    reset_chipid(); regs.owned_decode_test = false; before_mapping(4);
    reset_chipid(); regs.owned_layout_test = false; before_mapping(4);
    reset_chipid(); regs.match_test = false; before_mapping(4);
    reset_chipid(); regs.assign_test = true; before_mapping(4);
    reset_chipid(); regs.decode_pending = true; before_mapping(4);
    reset_chipid(); regs.bridge_decode = true; before_mapping(4);
    reset_chipid(); regs.chipid_test = true; before_mapping(4);
    reset_chipid(); regs.bar0 = cfg; before_mapping(4);
    reset_chipid(); regs.erom_test = true; before_mapping(4);
    reset_chipid(); regs.rom_test = true; before_mapping(4);
    reset_chipid(); regs.extcfg_test = true; before_mapping(4);
    reset_chipid(); regs.match_trace = NULL; before_mapping(4);
    reset_chipid(); trace.caps[1] ^= 1; before_mapping(4);
    reset_chipid(); bad_read = 8; command_mask = PCI_COMMAND_MASTER; before_mapping(4);
    reset_chipid(); cfg[WIN] = 0x18000000; before_mapping(4);
    reset_chipid(); cfg[SPROM] ^= 1; before_mapping(4);
    reset_chipid(); map_failed = true; check(false, 4);
    assert(maps == 1 && !unmaps);
    for (unsigned int i = 1; i <= 4; i++) {
        reset_chipid(); conflict = i; before_mapping(i);
        reset_chipid(); bad_size = i; before_mapping(i);
    }
    for (unsigned int i = 0; i < ARRAY_SIZE(wrong_ids); i++) {
        reset_chipid(); bar0_word = wrong_ids[i]; check(false, 4);
        assert(bar_reads == 1 && page_checks == 6 && page_writes == 2);
    }

    /* Inject each fault at the same transaction as the successful run.
     * No preflight fault may reach a mapping, and no earlier fault may
     * reach the single memory load. Never repeat even a failed load.
     */
    for (unsigned int i = 1; i <= cfg_count; i++) {
        reset_chipid(); bad_read = i; check(false, 4);
        assert(reads >= i && maps == (i > 15) && bar_reads == (i > 81));
    }
    for (unsigned int i = 1; i <= dbi_count; i++) {
        reset_chipid(); bad_bridge = i; check(false, 4);
        assert(bridge_reads >= i && bar_reads == (i > before_bar));
    }
    for (unsigned int i = 1; i <= 6; i++) {
        reset_chipid(); dropped = i; check(false, 4);
        assert(writes >= i && bar_reads == (i > 3));
    }
    for (unsigned int i = 1; i <= 10; i++) {
        reset_chipid(); drop_window = i; check(false, 4);
        assert(window_writes >= i && bar_reads == (i > 5));
    }
    for (unsigned int i = 1; i <= 4; i++) {
        reset_chipid(); drop_command = i; check(false, 4);
        assert(command_writes >= i && bar_reads == (i > 2));
    }
    for (unsigned int i = 1; i <= 2; i++) {
        reset_chipid(); drop_page = i; check(false, 4);
        assert(page_writes == (i == 1 ? 1 : 3) && bar_reads == (i > 1));
        reset_chipid(); stop_failure = i; check(false, 4);
        assert(regs.decode_pending && page_writes == 1 && bar_reads == 1 && unmaps == 1);
    }
    printf("PCI owned ChipCommon checked %u CFG0 faults, %u bridge faults, 22 drops, "
           "six wrong IDs and two stuck decoders.\n", cfg_count, dbi_count);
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

    reset_owned(); check(true, 4);
    assert(reads == 88 && layout_reads == 8 && writes == 6 && window_writes == 10);
    for (unsigned int i = 1; i <= 88; i++) {
        reset_owned(); bad_read = i; check(false, 4);
        assert(reads >= bad_read);
    }
    for (unsigned int i = 8; i <= 88; i += 8) {
        reset_owned(); bad_read = i; command_mask = PCI_COMMAND_MASTER; check(false, 4);
    }
    for (unsigned int i = 1; i <= 6; i++) {
        reset_owned(); dropped = i; check(false, 4);
        assert(writes >= dropped);
    }
    for (unsigned int i = 1; i <= 10; i++) {
        reset_owned(); drop_window = i; check(false, 4);
        assert(window_writes >= drop_window);
    }
    for (unsigned int i = 1; i <= 4; i++) {
        reset_owned(); conflict = i; check(false, i);
    }
    for (unsigned int i = 1; i <= 3; i++) {
        reset_owned(); stale_window = i; check(false, 4);
    }
    reset_owned(); regs.match_test = false; check(false, 4);
    reset_owned(); regs.layout_test = true; check(false, 4);
    reset_owned(); regs.decode_test = true; check(false, 4);
    puts("PCI owned layout checked 99 read faults, 16 dropped writes and full restore before release.");

    reset_decode(); check(true, 4);
    assert(reads == 120 && layout_reads == 40 && writes == 6 && window_writes == 10);
    assert(command_writes == 4 && !regs.decode_pending && !regs.bridge_decode);
    assert(!memcmp(ep_states, (u32[]){0, 2, 2, 2, 0}, sizeof(ep_states)));
    assert(!memcmp(root_states, (u32[]){0, 0, 2, 0, 0}, sizeof(root_states)));
    unsigned int checks = bridge_reads;
    assert(checks == 135);
    for (unsigned int i = 1; i <= 120; i++) {
        reset_decode(); bad_read = i; check(false, 4);
        assert(reads >= bad_read);
        if (!(i % 8)) {
            reset_decode(); bad_read = i; command_mask = PCI_COMMAND_MASTER; check(false, 4);
        }
    }
    for (unsigned int i = 1; i <= checks; i++) {
        reset_decode(); bad_bridge = i; check(false, 4);
        assert(bridge_reads >= bad_bridge);
    }
    for (unsigned int i = 1; i <= 6; i++) {
        reset_decode(); dropped = i; check(false, 4);
        assert(writes >= dropped);
    }
    for (unsigned int i = 1; i <= 10; i++) {
        reset_decode(); drop_window = i; check(false, 4);
        assert(window_writes >= drop_window);
    }
    for (unsigned int i = 1; i <= 4; i++) {
        reset_decode(); drop_command = i; check(false, 4);
        assert(command_writes >= drop_command);
        reset_decode(); conflict = i; check(false, i);
    }
    for (unsigned int i = 1; i <= 2; i++) {
        reset_decode(); stop_failure = i; check(false, 4);
        assert(regs.decode_pending && !regs.bridge_decode);
    }
    reset_decode(); regs.owned_layout_test = false; check(false, 4);
    reset_decode(); regs.chipid_test = true; check(false, 4);
    reset_decode(); regs.bar0 = cfg; check(false, 4);
    reset_decode(); regs.match_test = false; check(false, 4);
    reset_decode(); regs.decode_test = true; check(false, 4);
    reset_decode(); regs.layout_test = true; check(false, 4);
    printf("PCI owned decode checked 135 CFG0 faults, %u bridge faults, 20 drops and two stuck decoders.\n", checks);

    test_chipid();
    return 0;
}
