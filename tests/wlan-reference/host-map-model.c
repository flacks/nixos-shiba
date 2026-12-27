// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the retained decoder path with the PCI resource tree held. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <linux/pci_regs.h>

typedef uint32_t u32;
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define __iomem
#define usleep_range(lo, hi) ((void)0)
#define pr_err(...) ((void)0)
#define shiba_pma_setting_check(...) (assert(0), -EIO)
#define shiba_coreinfo_read(...) (assert(0), -EIO)
#define shiba_oobr_read(...) (assert(0), -EIO)
#define shiba_oobr_cores_read(...) (assert(0), -EIO)
#define shiba_erom_pointer(...) (assert(0), -EIO)
#define shiba_pci_load(...) (assert(0), -EIO)
struct shiba_route {
    u32 link, atu[7], mem[4], windows[2][7];
    bool endpoint_decode;
};
struct shiba_train_trace {
    u32 header[12], caps[12], selector[2], rom[2], extcfg[2];
    unsigned int nr_caps;
};
struct shiba_phy_io {
    void *cfg, *bridge, *outbound, *elbi, *bar0, *pci;
    bool decode_pending, bridge_decode, layout_test, oobr_cores_test, erom_test;
    bool rom_test, extcfg_test;
    u32 bar0_page, chipid;
};
struct shiba_wlan_link {
    struct shiba_phy_io regs;
    struct { struct shiba_train_trace train; } trace;
};
struct mutex { int unused; };
struct pci_dev { u32 start[6]; };
#define pci_resource_start(dev, n) ((dev)->start[n])
static u32 dbi[128], cfg[128], windows[0x41c/4], word;
static unsigned int stores, drop, samples, corrupt, maps, unmapped, id;
static bool fail_map;
static u32 readl(const void *addr)
{
    u32 value = *(const u32 *)addr;
    if (addr == &word) {
        assert(maps == unmapped + 1 && windows[0x204/4] == BIT(31));
        assert(dbi[1] == 0x100002 && cfg[1] == 0x100002);
        assert(cfg[0x80/4] == 0x18000000 && cfg[0x88/4] == 0x80080);
        assert(cfg[4] == 0x60400004 && cfg[6] == 0x60000004 && cfg[8] == 0x6050000c);
        id++;
    }
    return ++samples == corrupt ? value ^ 0x10 : value;
}

static void writew(uint16_t v, void *addr)
{
    assert((addr == &dbi[1] || addr == &cfg[1]) && (v == 0 || v == PCI_COMMAND_MEMORY));
    assert(dbi[8] == 0x60506000 && windows[0x204/4] == BIT(31));
    if (addr == &dbi[1])
        assert(cfg[1] == 0x100002);
    else
        assert(dbi[1] == 0x100000);
    if (++stores != drop)
        *(u32 *)addr = 0x100000 | v;
}

static void writel(u32 v, void *addr)
{
    if (addr == &windows[0x204 / 4]) {
        assert(v == BIT(31) || !v);
    } else {
        assert(!windows[0x204 / 4]);
        assert(dbi[1] == 0x100000 && cfg[1] == 0x100000);
        assert(addr == &dbi[8] || addr == &cfg[4] || addr == &cfg[6] ||
               addr == &cfg[8] || addr == &cfg[0x80 / 4] ||
               addr == &windows[0x208 / 4] || addr == &windows[0x210 / 4] ||
               addr == &windows[0x214 / 4]);
    }
    if (++stores != drop)
        *(u32 *)addr = v;
}
static void *ioremap(u32 start, unsigned int size)
{
    assert(start == 0x60400000 && size == sizeof(u32) && maps == unmapped);
    if (fail_map)
        return NULL;
    maps++;
    return &word;
}
static void iounmap(void *addr)
{
    assert(addr == &word && maps == unmapped + 1);
    unmapped++;
}
static int shiba_release_active(struct shiba_phy_io *r, bool on)
{
    assert(on && r->cfg == cfg);
    return 0;
}
static int shiba_atu_check(struct shiba_phy_io *, struct shiba_route *);
static bool shiba_bridge_matches(struct shiba_phy_io *, u32, u32, u32);
static int shiba_cfg_guard(struct shiba_phy_io *r, bool live, bool enabled, u32 mem)
{
    assert(live && enabled);
    return shiba_bridge_matches(r, 0x10100, BIT(31), mem) ? 0 : -EBUSY;
}
static int shiba_cfg_check(struct shiba_phy_io *r, bool live, bool enabled)
{
    return shiba_cfg_guard(r, live, enabled, 0);
}
#include "host-map-pci.h"
#include "host-map.h"

static int cycle(unsigned int fault, unsigned int missing, unsigned int type)
{
    static const u32 header[] = { 0x444414e4, 0x100000, 0x02800003, 0,
                                 4, 0, 4, 0, 12, 0, 0x439814e4, 0x48 };
    struct shiba_host h = {0};
    struct shiba_train_trace *t = &h.link.trace.train;
    struct pci_dev ep = { .start = { 0x60400000, 0, 0x60000000, 0, 0x60500000 } };
    memset(windows, 0, sizeof(windows));
    memset(dbi, 0, sizeof(dbi));
    dbi[1] = 0x100000;
    dbi[3] = 0x10000;
    dbi[6] = SHIBA_CFG_BUSES;
    dbi[9] = 0x10001;
    dbi[15] = 0x1ff;
    memcpy(windows, shiba_cfg_live, sizeof(shiba_cfg_live));
    memcpy(&windows[0x200 / 4], shiba_cfg_idle, sizeof(shiba_cfg_idle));
    memcpy(&windows[0x400 / 4], shiba_cfg_idle, sizeof(shiba_cfg_idle));
    memcpy(t->header, header, sizeof(header));
    memcpy(cfg, header, sizeof(header));
    cfg[0x80/4] = SHIBA_BAR0_RESET;
    cfg[0x88/4] = SHIBA_SPROM_RESET;
    memcpy(t->caps, shiba_known_caps, sizeof(shiba_known_caps));
    t->nr_caps = ARRAY_SIZE(shiba_known_caps);
    h.link.regs = (struct shiba_phy_io){ .cfg = cfg, .bridge = dbi, .outbound = windows };
    samples = stores = maps = unmapped = id = 0;
    corrupt = fault;
    drop = missing;
    word = type == 1 ? 0x70034398 : 0x60034398;
    fail_map = type == 2;
    if (type == 3)
        ep.start[4] += 0x100000;
    int ret = shiba_host_map(&h, &ep);
    for (unsigned int i = 0; !ret && i < 3; i++)
        ret = shiba_host_identity(&h);
    int undo = shiba_host_unmap(&h);
    assert(maps == unmapped);
    if (!undo) {
        assert(!memcmp(cfg, header, sizeof(header)));
        assert(!memcmp(&dbi[8], shiba_route_idle.mem, sizeof(shiba_route_idle.mem)));
        assert(!memcmp(&windows[0x200/4], shiba_cfg_idle, sizeof(shiba_cfg_idle)));
        assert(dbi[1] == 0x100000 && cfg[0x80/4] == SHIBA_BAR0_RESET);
    }
    return ret ?: undo;
}

int main(void)
{
    assert(!cycle(0, 0, 0) && stores == 22 && id == 3 && maps == 3);
    unsigned int count = samples;
    for (unsigned int i = 1; i <= count; i++)
        assert(cycle(i, 0, 0));
    for (unsigned int i = 1; i <= 22; i++)
        assert(cycle(0, i, 0));
    for (unsigned int i = 1; i <= 3; i++)
        assert(cycle(0, 0, i));
    printf("Host map rejected %u corrupt reads, 22 dropped stores, wrong ID, failed map and BAR mismatch.\n", count);
    return 0;
}
