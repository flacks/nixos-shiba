// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the retained decoder path with the PCI resource tree held. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <linux/pci_regs.h>

typedef uint8_t u8;
typedef uint32_t u32;
#define CONFIG_SHIBA_WLAN_CLIENT 1
#define PCI_CLASS_BRIDGE_PCI_NORMAL 0x060400
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define IS_ENABLED(x) (x)
/* Replay the same host gate with the preflight profile both on and off. */
#define CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT preflight
static bool preflight;
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define __iomem
#define usleep_range(lo, hi) ((void)0)
static char report[256];
static bool recording;
static void pr_err(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void pr_err(const char *fmt, ...)
{
    if (!recording)
        return;
    size_t used = strlen(report), left = sizeof(report) - used;
    va_list args;
    va_start(args, fmt);
    int n = vsnprintf(report + used, left, fmt, args);
    va_end(args);
    assert(n > 0 && (size_t)n < left);
}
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
    bool rom_test, extcfg_test, owned_chipid_test, live_config_test;
    u32 bar0_page, chipid;
};
struct shiba_wlan_link {
    struct shiba_phy_io regs;
    struct { struct shiba_train_trace train; } trace;
};
struct mutex { int unused; };
struct notifier_block { int unused; };
struct pci_dev { u32 start[6]; };
#define pci_resource_start(dev, n) ((dev)->start[n])
static u32 dbi[0x8c0/4], cfg[128], windows[0x41c/4], elbi[0x300/4], word;
static u32 endpoint_cmd;
static unsigned int stores, drop, samples, corrupt, maps, unmapped, id;
static bool fail_map;
/* Sample numbers start at one. Each attempt checks two samples, then
 * at most one readback. Only the endpoint PMCSR can be written here.
 */
static struct restore_fault {
    unsigned int sample, bad_id, bad_pm, drops;
    bool raise_pme;
} *fault;
static u32 readl(const void *addr)
{
    u32 value = *(const u32 *)addr;
    if (fault && addr == dbi) {
        fault->sample++;
        assert(fault->sample <= 6);
        if (fault->bad_id & BIT(fault->sample))
            value ^= 1;
    }
    if (fault && addr == &cfg[0x4c/4] && (fault->bad_pm & BIT(fault->sample)))
        value ^= 1;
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
    if (addr == &cfg[0x4c/4]) {
        assert(!dbi[8] && !windows[0x204/4]);
        assert(!(cfg[1] & 0xffff) && !(dbi[1] & 0xffff));
        u32 status = cfg[0x4c/4] & PCI_PM_CTRL_PME_STATUS;
        u32 control = cfg[0x4c/4] & ~PCI_PM_CTRL_PME_STATUS;
        assert((control == 0x4108 && v == 0x4008) || (control == 0x4008 && v == 0x4108));
        if (fault && fault->drops) {
            fault->drops--;
            return;
        }
        if (fault && fault->raise_pme)
            status |= PCI_PM_CTRL_PME_STATUS;
        cfg[0x4c/4] = v | status;
        return;
    }
    assert((addr == &dbi[1] || addr == &cfg[1]) && (v == 0 || v == PCI_COMMAND_MEMORY));
    assert(dbi[8] == 0x60506000 && windows[0x204/4] == BIT(31));
    if (addr == &dbi[1])
        assert(cfg[1] == endpoint_cmd);
    else
        assert(dbi[1] == 0x100000);
    if (++stores != drop)
        *(u32 *)addr = (*(u32 *)addr & 0xffff0000) | v;
}

static void writel(u32 v, void *addr)
{
    if (addr == &windows[0x204 / 4]) {
        assert(v == BIT(31) || !v);
    } else {
        assert(!windows[0x204 / 4]);
        assert(dbi[1] == 0x100000 && cfg[1] == (endpoint_cmd & 0xffff0000));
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
static struct shiba_phy_io *shiba_live_io;
#include "host-config.h"
#include "host-map-pci.h"
#include "host-map.h"

/* Linux device lifetime and the DHD restore result are modeled here.
 * The unmap, live config and bus removal functions come from the kernel.
 */
#define to_pci_host_bridge(dev) NULL
#define pci_stop_root_bus(bus) ((void)0)
#define pci_bus_set_ops(bus, ops) ((void)0)
#define put_device(dev) ((void)0)
#define pci_dev_put(dev) ((void)0)
#define pci_remove_root_bus(bus) ((void)0)
#define pci_free_host_bridge(bridge) ((void)(bridge))
#define shiba_runtime_restore(h) ((h)->fault ? -EIO : 0)
#include "host-remove.h"

static const u32 header[] = { 0x444414e4, 0x100000, 0x02800003, 0,
                              4, 0, 4, 0, 12, 0, 0x439814e4, 0x48 };
static const struct pci_dev endpoint = { .start = { 0x60400000, 0, 0x60000000, 0, 0x60500000 } };

static void prepare(struct shiba_host *h)
{
    struct shiba_train_trace *t = &h->link.trace.train;
    endpoint_cmd = 0x00100002;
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
    h->link.regs = (struct shiba_phy_io){ .cfg = cfg, .bridge = dbi, .outbound = windows };
    samples = stores = maps = unmapped = id = 0;
    corrupt = drop = 0;
    fail_map = false;
}

static int cycle(unsigned int fault, unsigned int missing, unsigned int type)
{
    struct shiba_host h = {0};
    struct pci_dev ep = endpoint;
    prepare(&h);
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

enum stop_case {
    DRAINED, NO_CLIENT, NO_MASTER, NO_DRAIN, OFFLINE, QUARANTINE, RESTORE_ERROR, PREFLIGHT
};

static void prepare_config(struct shiba_host *h)
{
    prepare(h);
    dbi[0] = 0xa5a5144d;
    dbi[2] = 1;
    dbi[0x44/4] = 8;
    dbi[0x80/4] = SHIBA_CFG_LINK;
    dbi[0x8c/4] = 0x10000;
    elbi[SHIBA_APP_LTSSM_ENABLE/4] = 1;
    elbi[SHIBA_APP_XFER_PENDING/4] = 1;
    elbi[SHIBA_RDLH_LINKUP/4] = SHIBA_TRAIN_L0;
    h->link.regs.elbi = elbi;
    h->link.regs.live_config_test = h->link.regs.owned_chipid_test = true;
    shiba_live_io = &h->link.regs;
    shiba_config = (struct shiba_config_state){ .active = shiba_direct_config(shiba_live_io) };
    shiba_root = shiba_ep = (struct shiba_root_image){0};
    memcpy(shiba_root.baseline, dbi, sizeof(shiba_root.baseline));
    memcpy(shiba_root.words, dbi, sizeof(shiba_root.words));
    shiba_root.words[2] |= PCI_CLASS_BRIDGE_PCI_NORMAL << 8;
    cfg[0x4c/4] = 0x4108;
    memcpy(shiba_ep.baseline, cfg, sizeof(shiba_ep.baseline));
    memcpy(shiba_ep.words, cfg, sizeof(shiba_ep.words));
    assert(shiba_config_verify(true, false));
    cfg[1] |= PCI_STATUS_INTERRUPT << 16;
    assert(!shiba_config_verify(true, false));
    cfg[1] = header[1];
    assert(shiba_config_write(&shiba_ep, 0x4c, 2, 0xc008, 0x4008));
}

/* A live endpoint retained PCI_STATUS_INTERRUPT after MSI shutdown.
 * PCI_COMMAND must go from MEM to zero using a 16-bit write. The high
 * status halfword must survive every step, including final verification.
 */
static void stop_case(enum stop_case mode, u32 ep_change, u32 port_change, bool success)
{
    struct shiba_host h = {0};
    struct pci_dev ep = endpoint;

    preflight = mode == PREFLIGHT;
    prepare_config(&h);
    assert(!shiba_host_map(&h, &ep));
    assert(cfg[1] == 0x00100002 && cfg[0x4c/4] == 0x4008);

    h.online = mode != OFFLINE;
    h.client = mode == NO_CLIENT ? NULL : &ep;
    h.master_attempted = mode != NO_MASTER;
    h.draining = mode != NO_DRAIN;
    h.quarantined = mode == QUARANTINE;
    h.fault = mode == RESTORE_ERROR;
    cfg[1] ^= ep_change;
    endpoint_cmd = cfg[1];
    dbi[1] ^= port_change;
    int ret = shiba_host_remove_bus(&h);
    assert(!shiba_config.client_drained);
    assert((cfg[1] & 0xffff0000) == (endpoint_cmd & 0xffff0000));
    if (success) {
        assert(!ret && !shiba_config.depth && shiba_config.undos == 1);
        assert(cfg[1] == (endpoint_cmd & 0xffff0000) && cfg[0x4c/4] == 0x4108);
        assert(!h.link.regs.decode_pending && !h.link.regs.bridge_decode);
    } else {
        assert(ret && shiba_config.depth == 1 && !shiba_config.undos);
        assert(cfg[0x4c/4] == 0x4008);
    }
    shiba_live_io = NULL;
}

static void test_stop(void)
{
    const u32 intx = PCI_STATUS_INTERRUPT << 16;

    stop_case(DRAINED, 0, 0, true);
    stop_case(DRAINED, intx, 0, true);
    for (enum stop_case mode = NO_CLIENT; mode <= PREFLIGHT; mode++)
        stop_case(mode, intx, 0, false);
    stop_case(DRAINED, intx, intx, false);
    /* MEM is already set in the trace. Perturb every other bit. */
    for (unsigned int bit = 0; bit < 32; bit++)
        if (BIT(bit) != intx && BIT(bit) != PCI_COMMAND_MEMORY)
            stop_case(DRAINED, intx | BIT(bit), 0, false);
    puts("Drained INTx passed decoder release and PMCSR restore. Rejected 38 unsafe variants.");
}

/* A transient still fails the stop, even when the second attempt
 * restores the original word. The old terminal error must remain absent
 * on a successful retry and present on an unrecoverable failure.
 */
#ifdef CONFIG_SHIBA_RAM_WLAN_REPEAT
#define DIAG(line) "station config failed stage=" line "\n"
#define EP(stage) DIAG(stage " bus=1 offset=4c")
#else
#define DIAG(line) ""
#define EP(stage) ""
#endif
#define FAILED "PCI config restore failed bus 1 offset 4c\n"

static void test_restore(void)
{
    static const struct {
        struct restore_fault inject;
        unsigned int prior, reads, undos, depth;
        const char *expected;
    } cases[] = {
        { { .bad_id = BIT(1) }, 0, 4, 1, 0, EP("sample") },
        { { .bad_id = BIT(2) }, 0, 5, 1, 0, EP("sample") },
        { { .bad_pm = BIT(2) }, 0, 5, 1, 0, EP("unstable") },
        { { .bad_pm = BIT(1) | BIT(2) }, 0, 5, 1, 0, EP("foreign") },
        { { .bad_id = BIT(3) }, 0, 5, 1, 0, EP("readback") },
        { { .bad_pm = BIT(3) }, 0, 5, 1, 0, EP("changed") },
        { { .drops = 1 }, 0, 6, 2, 0, EP("dropped") },
        { { .drops = 2 }, 0, 6, 2, 1, EP("dropped") FAILED },
        { {0}, 2, 4, 0, 1, EP("exhausted") FAILED },
        /* The second problem must not replace the first diagnosis. */
        { { .bad_id = BIT(4), .drops = 1 }, 0, 4, 1, 1, EP("dropped") FAILED },
    };
    struct shiba_host h = {0};
    for (unsigned int i = 0; i < ARRAY_SIZE(cases); i++) {
        prepare_config(&h);
        shiba_config.client_drained = true;
        cfg[1] |= PCI_STATUS_INTERRUPT << 16;
        shiba_config.changes[0].restores = cases[i].prior;
        struct restore_fault f = cases[i].inject;
        fault = &f;
        report[0] = 0;
        recording = true;
        assert(shiba_config_restore(true) == -EIO);
        recording = false;
        fault = NULL;
        assert(!strcmp(report, cases[i].expected));
        assert(f.sample == cases[i].reads && shiba_config.undos == cases[i].undos);
        assert(shiba_config.depth == cases[i].depth && !shiba_config.pme);
        assert(cfg[0x4c/4] == (cases[i].depth ? 0x4008 : 0x4108));
        assert(cfg[0x4c/4] == shiba_ep.words[0x4c/4]);
    }
    prepare_config(&h);
    report[0] = 0;
    recording = true;
    assert(shiba_config_restore(false) == -EIO);
    recording = false;
    assert(!strcmp(report, DIAG("wrong-owner bus=0 offset=4c")));
    assert(shiba_config.depth == 1 && !shiba_config.undos && cfg[0x4c/4] == 0x4008);
    shiba_live_io = NULL;
}

static void test_pme(void)
{
    const u32 pending = PCI_PM_CTRL_PME_STATUS;
    struct shiba_host h = {0};
    /* Both pending means the port is observed first. Also inject a new
     * endpoint wake after the restore write, visible only on readback. */
    for (unsigned int mode = 0; mode <= 4; mode++) {
        bool port = mode & 1, child = (mode & 2) || mode == 4;
        struct restore_fault f = { .raise_pme = mode == 4 };
        prepare_config(&h);
        if (port)
            dbi[0x44/4] |= pending;
        if (mode & 2)
            cfg[0x4c/4] |= pending;
        fault = &f;
        report[0] = 0;
        recording = true;
        assert(shiba_config_restore(true) == (mode ? -EAGAIN : 0));
        recording = false;
        fault = NULL;
        const char *expected = !mode ? "" : port ? DIAG("pme bus=0") : DIAG("pme bus=1");
        assert(!strcmp(report, expected));
        assert(f.sample == 3 && !shiba_config.depth && shiba_config.undos == 1);
        assert(shiba_config.pme == !!mode);
        assert(dbi[0x44/4] == (8 | (port ? pending : 0)));
        assert(cfg[0x4c/4] == (0x4108 | (child ? pending : 0)));
    }
    shiba_live_io = NULL;
    puts("Checked config restore retries, terminal failures and sticky PME status.");
#ifdef CONFIG_SHIBA_RAM_WLAN_REPEAT
    /* The station reports -EIO for a PME even after a clean rollback.
     * Verify the source is visible before the generic stop error. */
    struct pci_dev ep = endpoint;
    prepare_config(&h);
    assert(!shiba_host_map(&h, &ep));
    h.online = h.master_attempted = h.draining = true;
    h.client = &ep;
    cfg[0x4c/4] |= pending;
    report[0] = 0;
    recording = true;
    assert(shiba_host_remove_bus(&h) == -EIO);
    recording = false;
    assert(!strcmp(report, DIAG("pme bus=1") "station stop failed stage=config-restore error=-5\n"));
    assert(!shiba_config.depth && shiba_config.undos == 1);
    assert(cfg[0x4c/4] == (0x4108 | pending));
    puts("Repeat station classified the first PME source and kept the stop error.");
#endif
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
    test_stop();
    test_restore();
    test_pme();
    printf("Host map rejected %u corrupt reads, 22 dropped stores, wrong ID, failed map and BAR mismatch.\n", count);
    return 0;
}
