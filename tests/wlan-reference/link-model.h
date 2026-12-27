// SPDX-License-Identifier: GPL-2.0-only
/* Retain the real calibrated link across the return from start. The independent
 * GPIO power model exercises the radio and CLKREQ transitions and their delays.
 * Here we mock those transitions, UFS and the platform mapping lifetime.
 */
enum link_fault {
    LINK_OK, NO_UFS, UFS_BUSY, UFS_UNBOUND, UFS_IDLE, ALREADY_RETAINED,
    NO_GROUP, MAP_FIRST, MAP_LAST = MAP_FIRST + 6,
};
static enum link_fault link_fault;
static unsigned ufs_refs, ufs_pm, group, maps;
static bool ufs_locked, link_mux;
static struct fake_driver storage_driver = { "exynos-ufshc" };
static struct device ufs = { .driver = &storage_driver };

static struct device *shiba_wlan_device(const char *path, const char *compat)
{
    assert(!strcmp(path, "/shiba-ufs-handoff/ufs@13200000"));
    assert(!strcmp(compat, "google,zumapro-ufs"));
    if (link_fault == NO_UFS) return NULL;
    ufs_refs++;
    if (link_fault == UFS_UNBOUND) ufs.driver = NULL;
    return &ufs;
}

static int device_trylock(struct device *dev)
{
    assert(dev == &ufs && !ufs_locked);
    if (link_fault == UFS_BUSY) return 0;
    ufs_locked = true;
    return 1;
}

static int pm_runtime_get_if_active(struct device *dev)
{
    assert(dev == &ufs && ufs_locked);
    if (link_fault == UFS_IDLE) return 0;
    return ++ufs_pm;
}

static void device_unlock(struct device *dev)
{
    assert(dev == &ufs && ufs_locked);
    ufs_locked = false;
}

static void pm_runtime_put_noidle(struct device *dev)
{
    assert(dev == &ufs && !ufs_locked && ufs_pm == 1 && !mapped && !group);
    assert(!clkreq.taken && !en.taken && !rst.taken);
    ufs_pm--;
}

static void put_device(struct device *dev)
{
    assert(dev == &ufs && ufs_refs == 1 && !ufs_pm);
    ufs_refs--;
}

static void release_ref(struct device **dev)
{
    if (*dev) put_device(*dev);
}

static int shiba_wlan_check(struct platform_device *p, u32 *val)
{
    assert(p == &host && !ufs_locked && ufs_pm);
    *val = link_fault == ALREADY_RETAINED ? 0x4c0 : 0xc0;
    return 0;
}

static void *devres_open_group(struct device *dev, void *id, int gfp)
{
    assert(is_port(dev) && !gfp && !group && !ufs_locked && ufs_pm);
    if (link_fault == NO_GROUP) return NULL;
    group = 1;
    return id;
}

static unsigned char link_dbg[0xd000], link_soc[0x5000], link_dbi[0x381000];

static void *devm_ioremap_resource(struct device *dev, struct resource *res)
{
    struct resource *order[] = { &soc, &dbg, &phy, &ctrl, &pcs_res, &dbi_res, &cfg_res };
    void *bases[] = { link_soc, link_dbg, pma, apb, pcs, link_dbi, cfg_word };

    assert(group == 1 && is_port(dev) && maps < ARRAY_SIZE(order));
    assert(res == order[maps] && !sets && !ufs_locked && ufs_pm);
    if (link_fault == MAP_FIRST + maps) return NULL;
    return bases[maps++];
}

static void devres_close_group(struct device *dev, void *id)
{
    struct shiba_phy_io *regs = id;

    assert(group == 1 && is_port(dev));
    group = 2;
    if (maps != 7) return;
    /* Verify the offsets into the contiguous devm resources, then hand
     * the subwindows to the existing split-window MMIO model.
     */
    assert(regs->soc == link_soc + 0x4000 && regs->udbg == link_dbg + 0xc700);
    assert(regs->bridge == link_dbi && regs->dbi_cap == link_dbi + 0x34);
    assert(regs->dbi_eq == link_dbi + 0x890 && regs->outbound == link_dbi + 0x300000);
    assert(regs->cfg == cfg_word);
    regs->soc = window;
    regs->udbg = status;
    regs->bridge = bridge_page;
    regs->dbi_cap = bridge_page + 0x34 / 4;
    regs->dbi_eq = bridge_page + 0x890 / 4;
    regs->outbound = outbound_page;
    mapped = 8;
    claims = 7;
}

static void devres_release_group(struct device *dev, void *id)
{
    assert(group == 2 && is_port(dev) && id && !ufs_locked && ufs_pm && !enabled);
    assert(!(pmu.value & 1));
    group = claims = mapped = 0;
}

static struct gpio_desc *take_clkreq(struct device *dev, struct gpio_desc *r, struct gpio_desc *e)
{
    assert(is_port(dev) && r->taken && e->taken && !clkreq.taken);
    clkreq.taken = 1;
    return &clkreq;
}

static int begin_training(struct shiba_phy_io *regs, struct shiba_phy_pll_trace *t, bool *pending)
{
    assert(!releasing && !ufs_locked && ufs_pm && regs->retained == latch && delay_checks == 1);
    releasing = true;
    pulse_start = pin_step;
    int ret = shiba_release_cycle_start(regs, t, pending);
    if (!*pending) {
        pin_step = pulse_start;
        releasing = false;
        bit10_blocked = regs->uncertain;
    }
    return ret;
}

static int end_training(struct shiba_phy_io *regs, struct shiba_phy_pll_trace *t, int ret)
{
    assert(releasing && !ufs_locked && ufs_pm);
    ret = shiba_release_stop(regs, t, ret);
    pin_step = pulse_start;
    pin_fail = 0;
    releasing = false;
    bit10_blocked = regs->uncertain;
    return ret;
}

/* The PLL model groups pin checks from the isolation request onward.
 * Keep the earlier board power check outside its per-group counters.
 */
static int link_power_check(struct regmap *map, struct gpio_desc *r, struct gpio_desc *e,
                            bool high, bool held, u32 *observed)
{
    if (!mapped) return 0;
    unsigned start = pin_step;
    int ret = shiba_power_check(map, r, e, high, held, observed);
    pin_step = start;
    return ret;
}

#define GFP_KERNEL 0
#define __free(t) __attribute__((cleanup(release_ref)))
#define no_free_ptr(p) ({ typeof(p) tmp = (p); (p) = NULL; tmp; })
#define IS_ERR_OR_NULL(p) (!(p))
#define PTR_ERR_OR_ZERO(p) ((p) ? 0 : -EIO)
#define dev_err(dev, ...) ((void)(dev))
#define devm_platform_ioremap_resource_byname(p,n) \
    devm_ioremap_resource(&(p)->dev, platform_get_resource_byname(p, IORESOURCE_MEM, n))
#define devm_pci_remap_cfg_resource(dev,r) devm_ioremap_resource(dev,r)
#define of_machine_is_compatible(name) (!strcmp(name, "google,ZUMA SHIBA"))
#define shiba_clkreq_claim take_clkreq
#define gpiochip_free_own_desc(d) do { assert((d) == &clkreq && clkreq.taken); clkreq.taken = 0; } while (0)
#define shiba_wlan_low(d,dir) ((dir) == GPIO_LINE_DIRECTION_IN ? 0 : shiba_wlan_low(d,dir))
#define shiba_power_idle(port) (assert(!mapped && !claims && !ufs_locked && ufs_pm), 0)
#define shiba_power_check link_power_check
#define shiba_clkreq_input(d,lev) (assert((d) == &clkreq && (lev) == 1), 0)
#define shiba_radio_start(map,r,e,s,...) (assert(!ufs_locked && ufs_pm), *(s) = true, low = waited = 1, 0)
#define shiba_clkreq_start(map,r,e,c,m,...) (assert(!ufs_locked && ufs_pm), *(m) = true, link_mux = true, 0)
#define shiba_clkreq_stop(c,r) (assert(link_mux && !ufs_locked), link_mux = false, (r))
#define shiba_radio_stop(port,map,r,e,c,s,rt,f,ret) \
    (assert(!mapped && !link_mux && !ufs_locked), low = 0, (ret))
#define shiba_release_cycle_start begin_training
#define shiba_release_stop end_training
#include "shiba-wlan-link.h"
#undef shiba_release_stop
#undef shiba_release_cycle_start
#undef shiba_radio_stop
#undef shiba_clkreq_stop
#undef shiba_clkreq_start
#undef shiba_radio_start
#undef shiba_clkreq_input
#undef shiba_power_check
#undef shiba_power_idle
#undef shiba_wlan_low
#undef gpiochip_free_own_desc
#undef shiba_clkreq_claim

static int exercise_link(void)
{
    struct shiba_wlan_link link = {};
    int ret = shiba_wlan_link_start(&host, &link);

    if (!ret) {
        assert(link.routed && !ufs_locked && ufs_pm == 1 && ufs_refs == 1 && !pci_locked);
        assert(link.regs.bridge == bridge_page && link.regs.cfg == cfg_word);
        assert(link.regs.outbound == outbound_page);
        assert(link.trace.train.header[0] == 0x444414e4 && link.trace.train.header[11] == 0x48);
        assert(link.trace.train.nr_caps == ARRAY_SIZE(shiba_known_caps));
        assert(!memcmp(link.trace.train.caps, shiba_known_caps, sizeof(shiba_known_caps)));
        assert(!stop_count && enabled && raised && !lowered && id_bus == 0x10100);
        assert(!memcmp(id_fields, final_route, sizeof(id_fields)));
        assert(shiba_wlan_link_start(&host, &link) == -EALREADY);
        ret = shiba_wlan_link_stop(&link);
        if (!ret) assert(link.trace.down_clocks_restored);
    }
    assert(shiba_wlan_link_stop(&link) == link.stop_error);
    assert(shiba_wlan_link_start(&host, &link) == -EALREADY);
    assert(!group && !ufs_locked && !low && !mapped && !claims && !ufs_pm);
    assert(!rst.taken && !en.taken && !clkreq.taken && !ufs_refs && !link_mux);
    if (link_fault == LINK_OK) {
        assert(raised && lowered && stop_count == 1 && !enabled && !reset_high);
        if (!link.regs.uncertain) {
            static const u32 idle[] = {0, 0, 0, 0, 0xfff, 0, 0};
            assert(id_undos == id_writes && !id_bus && !memcmp(id_fields, idle, sizeof(id_fields)));
        }
    } else {
        assert(!sets && !raised && !start_count && !id_writes);
    }
    return ret;
}

static void input_test(enum shiba_wlan_action mode, enum fault which, const char *sequence);

static void link_boot(void)
{
    pid_t child = fork();
    assert(child >= 0);
    if (!child) {
        train_mapping = id_mapping = powered = true;
        input_test(SHIBA_WLAN_SEQUENCE, DOWN_PMU, NULL);
        assert((bit10_result == 0) == (link_fault == LINK_OK && id_case == ID_OK));
        _exit(0);
    }
    int status;
    assert(waitpid(child, &status, 0) == child);
    if (!WIFEXITED(status) || WEXITSTATUS(status)) {
        fprintf(stderr, "Retained link case %d ID case %d position %u failed\n",
                link_fault, id_case, position);
        exit(1);
    }
}

static int run_link_cases(void)
{
    unsigned count = 0;
    id_case = ID_OK;
    position = 1;
    for (link_fault = LINK_OK; link_fault <= MAP_LAST; link_fault++) {
        link_boot();
        count++;
    }
    link_fault = LINK_OK;
    /* Recheck the route at handoff and again before returning it. */
    for (id_case = ID_WRONG_LINK; id_case < ID_END; id_case++) {
        unsigned limit = id_cases();
        if (id_case == ID_READ) limit += 64;
        if (id_case == ID_PMU) limit += 4;
        for (position = 1; position <= limit; position++) {
            link_boot();
            count++;
        }
    }
    printf("WLAN retained link start and stop passed %u scenarios.\n", count);
    return 0;
}
