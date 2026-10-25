/* Model kernel boundaries; execute the whole provider and real PHY core. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t u32;
#define __iomem
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((UINT32_MAX >> (31 - (h))) & (UINT32_MAX << (l)))
#define FIELD_PREP(m, v) (((u32)(v) << __builtin_ctz(m)) & (m))
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define GFP_KERNEL 0
#define IORESOURCE_MEM 0
#define THIS_MODULE NULL
#define EPROBE_DEFER 517
#define ENOTSUPP 524
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define IS_ERR_OR_NULL(p) (!(p) || IS_ERR(p))
#define MODULE_DEVICE_TABLE(a, b)
#define MODULE_DESCRIPTION(x)
#define MODULE_LICENSE(x)
#define module_platform_driver(d) static void *registration __attribute__((unused)) = &(d)
struct mutex { int locked; };
static void mutex_init(struct mutex *m) { m->locked = 0; }
static void mutex_lock(struct mutex *m) { assert(!m->locked); m->locked = 1; }
static void mutex_unlock(struct mutex *m) { assert(m->locked); m->locked = 0; }
struct device_node { bool domain; };
struct device { struct device_node *of_node; void *pm_domain; void *data; bool pm_enabled; int pm_count; };
struct resource { unsigned long start, end; };
struct platform_device { struct device dev; };
struct clk { unsigned long rate; bool enabled, exclusive; };
struct clk_bulk_data { const char *id; struct clk *clk; };
struct regmap { int unused; };
enum phy_mode { PHY_MODE_INVALID, PHY_MODE_USB_HOST, PHY_MODE_USB_DEVICE };
struct phy;
struct phy_ops { int (*init)(struct phy *); int (*exit)(struct phy *);
    int (*power_on)(struct phy *); int (*power_off)(struct phy *);
    int (*set_mode)(struct phy *, enum phy_mode, int); void *owner; };
struct phy { struct device dev; struct mutex mutex; const struct phy_ops *ops;
    void *data; void *pwr; int init_count, power_count; };
struct phy_provider { int unused; };
struct of_device_id { const char *compatible; };
struct platform_driver { int (*probe)(struct platform_device *); void (*remove)(struct platform_device *);
    struct { const char *name; const struct of_device_id *of_match_table; bool suppress_bind_attrs; } driver; };
static struct device_node node = { .domain = true };
static struct platform_device platform = { .dev.of_node = &node, .dev.pm_domain = &node };
static struct resource resource = {.start = 0x11110000, .end = 0x111101ff};
static struct regmap pmu;
static struct clk clocks[2] = {{.rate = 19200000}, {.rate = 100000000}};
static struct phy generic_phy, repeater;
static struct phy_provider provider;
static u32 words[128];
static unsigned writes, reads, elapsed, repeaters;
static unsigned cases, probe_step, probe_fault, pmu_calls, fail_pmu, pmu_value = 3;
static int fail_repeater_init, fail_repeater_exit, fail_clocks, fail_rate;
static bool extra_resource;
static unsigned fault_write, fault_count = 1;
static unsigned second_fault_write;
static bool accept_write_error;
static bool corrupt_readback;
static unsigned iddq_release, reset_release, enable_time;
static unsigned logs;
static void *allocation;
static struct { void (*action)(void *); void *data; } actions[8];
static unsigned action_count;
static bool phy_alive, provider_alive;
static void add_action(void (*action)(void *), void *data)
{ assert(action_count < ARRAY_SIZE(actions)); actions[action_count].action = action;
  actions[action_count++].data = data; }
static void disable_pm(void *data)
{ struct device *d = data; assert(!d->pm_count && !phy_alive); d->pm_enabled = false; }
static void destroy_phy(void *data) { (void)data; assert(!provider_alive); phy_alive = false; }
static void destroy_provider(void *data) { (void)data; provider_alive = false; }
static bool probe_error(void) { return ++probe_step == probe_fault; }
static struct resource *platform_get_resource(struct platform_device *p, int type, unsigned index)
{ (void)p; assert(type == IORESOURCE_MEM); return index && !extra_resource ? NULL : &resource; }
static unsigned long resource_size(struct resource *r) { return r->end - r->start + 1; }
static void *devm_kzalloc(struct device *d, size_t n, int flags)
{ (void)d; (void)flags; return probe_error() ? NULL : (allocation = calloc(1, n)); }
static bool of_property_read_bool(struct device_node *n, const char *name)
{ assert(!strcmp(name, "power-domains")); return n->domain; }
static void *devm_platform_ioremap_resource(struct platform_device *p, unsigned i)
{ (void)p; assert(!i); return probe_error() ? ERR_PTR(-EBUSY) : words; }
static struct regmap *syscon_regmap_lookup_by_phandle(struct device_node *n, const char *name)
{ (void)n; assert(!strcmp(name, "samsung,pmu-syscon")); return probe_error() ? ERR_PTR(-EPROBE_DEFER) : &pmu; }
static int regmap_read(struct regmap *m, unsigned reg, unsigned *value)
{ assert(m == &pmu && reg == 0x3eb0); if (++pmu_calls == fail_pmu) return -ENXIO;
  *value = pmu_value; return 0; }
static int devm_clk_bulk_get(struct device *d, unsigned n, struct clk_bulk_data *c)
{ (void)d; assert(n == 2); if (probe_error()) return -EPROBE_DEFER;
  assert(!strcmp(c[0].id, "ref") && !strcmp(c[1].id, "bus"));
  for (unsigned i = 0; i < n; i++) { c[i].clk = &clocks[i]; } return 0; }
static int clk_bulk_prepare_enable(unsigned n, struct clk_bulk_data *c)
{ if (fail_clocks) return -EAGAIN;
  for (unsigned i = 0; i < n; i++) { assert(!c[i].clk->enabled); c[i].clk->enabled = true; } return 0; }
static void clk_bulk_disable_unprepare(unsigned n, struct clk_bulk_data *c)
{ for (unsigned i = 0; i < n; i++) { assert(c[i].clk->enabled); c[i].clk->enabled = false; } }
static unsigned long clk_get_rate(struct clk *c) { return c->rate; }
static int clk_rate_exclusive_get(struct clk *c)
{ assert(!c->exclusive); if (fail_rate) return -EBUSY; c->exclusive = true; return 0; }
static void clk_rate_exclusive_put(struct clk *c) { assert(c->exclusive); c->exclusive = false; }
static int devm_pm_runtime_enable(struct device *d)
{ assert(!d->pm_enabled); if (probe_error()) return -ENOMEM;
  d->pm_enabled = true; add_action(disable_pm, d); return 0; }
static int pm_runtime_resume_and_get(struct device *d)
{ assert(d->pm_enabled); if (probe_error()) return -EHOSTDOWN; d->pm_count++; return 0; }
static void pm_runtime_put_noidle(struct device *d)
{ assert(d->pm_count > 0 && !phy_alive); d->pm_count--; }
static int devm_add_action_or_reset(struct device *d, void (*action)(void *), void *data)
{ (void)d; if (probe_error()) { action(data); return -ENOMEM; }
  add_action(action, data); return 0; }
static struct phy *devm_of_phy_get(struct device *d, struct device_node *n, const char *name)
{ (void)d; (void)n; assert(!strcmp(name, "repeater")); return probe_error() ? ERR_PTR(-EPROBE_DEFER) : &repeater; }
static int dev_err_probe(struct device *d, int e, const char *f, ...) { (void)d; (void)f; return e; }
static void dev_err(struct device *d, const char *f, ...) { (void)d; (void)f; logs++; }
#define dev_warn dev_err
static struct phy *devm_phy_create(struct device *d, struct device_node *n, const struct phy_ops *ops)
{ (void)d; (void)n; assert(platform.dev.pm_enabled && platform.dev.pm_count == 1);
  generic_phy.ops = ops; if (probe_error()) return ERR_PTR(-ENOMEM);
  phy_alive = true; add_action(destroy_phy, NULL); return &generic_phy; }
static void phy_set_drvdata(struct phy *p, void *data) { p->data = data; }
static void *phy_get_drvdata(struct phy *p) { return p->data; }
static void platform_set_drvdata(struct platform_device *p, void *data) { p->dev.data = data; }
static void *platform_get_drvdata(struct platform_device *p) { return p->dev.data; }
static void *of_phy_simple_xlate;
static struct phy_provider *devm_of_phy_provider_register(struct device *d, void *xlate)
{ (void)d; (void)xlate; if (probe_error()) return ERR_PTR(-EINVAL);
  provider_alive = true; add_action(destroy_provider, NULL); return &provider; }
static void check_mmio(void *address)
{
    assert(platform.dev.pm_count == 1 && clocks[0].enabled && clocks[1].enabled);
    assert(clocks[0].exclusive && address >= (void *)words && address < (void *)(words + 128));
    assert(pmu_value & BIT(0));
}
static u32 readl(void *address)
{
    check_mmio(address); reads++;
    if (corrupt_readback) { corrupt_readback = false; return ~*(u32 *)address; }
    return *(u32 *)address;
}
static void writel(u32 value, void *address)
{
    unsigned offset = (char *)address - (char *)words;
    u32 old = *(u32 *)address, mask;
    check_mmio(address); writes++;
    switch (offset) {
    case 0: mask = 0x33; break;
    case 4: mask = 0x471; break;
    case 8: mask = 0xfff00; break;
    case 12: mask = 0xf00; break;
    case 20: mask = 6; break;
    case 32: mask = 0x40; break;
    default: assert(false);
    }
    assert(!((old ^ value) & ~mask));
    bool fault = fault_write && writes >= fault_write && writes < fault_write + fault_count;
    fault = fault || (second_fault_write && writes == second_fault_write);
    if (fault && !accept_write_error) return;
    if (offset == 32 && !(value & BIT(6))) iddq_release = elapsed;
    if (offset == 0 && !(value & BIT(0))) {
        assert(elapsed - iddq_release >= 10); reset_release = elapsed;
    }
    if (offset == 4 && value & BIT(0) && !(old & BIT(0))) {
        assert(elapsed - reset_release >= 10); enable_time = elapsed;
    }
    if (offset == 0 && !(value & 0x30)) assert(elapsed - enable_time >= 3528);
    *(u32 *)address = value;
    if (fault) corrupt_readback = true;
}
static void usleep_range(unsigned low, unsigned high) { assert(high >= low); elapsed += low; }
static int phy_init(struct phy *p);
static int phy_exit(struct phy *p);
static int phy_pm_runtime_get_sync(struct phy *p) { (void)p; return 0; }
static void phy_pm_runtime_put(struct phy *p) { (void)p; }
static void phy_pm_runtime_put_sync(struct phy *p) { (void)p; }
static int regulator_enable(void *r) { (void)r; assert(false); return -EINVAL; }
static void regulator_disable(void *r) { (void)r; assert(false); }
/* ACTUAL_DRIVER */
/* ACTUAL_CORE */
static int repeater_init(struct phy *p)
{ (void)p; assert(!repeaters); if (fail_repeater_init) return -EREMOTEIO; repeaters++; return 0; }
static int repeater_exit(struct phy *p)
{ (void)p; assert(repeaters == 1); if (fail_repeater_exit) return -EPIPE; repeaters--; return 0; }
static const struct phy_ops repeater_ops = {.init = repeater_init, .exit = repeater_exit};
static struct zuma_eusb2 *state(void) { return platform.dev.data; }
static void release_devres(void)
{
    while (action_count) { action_count--; actions[action_count].action(actions[action_count].data); }
    assert(!platform.dev.pm_count && !platform.dev.pm_enabled && !phy_alive && !provider_alive);
}
static void fixture(u32 seed, unsigned long rate)
{
    release_devres(); free(allocation); allocation = NULL;
    platform = (struct platform_device) {.dev.of_node = &node, .dev.pm_domain = &node};
    node.domain = true;
    resource = (struct resource) {.start = 0x11110000, .end = 0x111101ff};
    memset(&generic_phy, 0, sizeof(generic_phy)); memset(&repeater, 0, sizeof(repeater));
    clocks[0] = (struct clk) {.rate = rate}; clocks[1] = (struct clk) {.rate = 100000000};
    for (unsigned i = 0; i < ARRAY_SIZE(words); i++) words[i] = seed;
    writes = reads = elapsed = repeaters = logs = 0;
    probe_step = probe_fault = pmu_calls = fail_pmu = 0; pmu_value = 3;
    fail_repeater_init = fail_repeater_exit = fail_clocks = fail_rate = 0;
    extra_resource = false; fault_write = second_fault_write = 0; fault_count = 1;
    accept_write_error = corrupt_readback = false;
    iddq_release = reset_release = enable_time = 0;
    repeater.ops = &repeater_ops;
    cases++;
}
static void probe(void)
{
    assert(!zuma_eusb2_probe(&platform));
    assert(!writes && platform.dev.pm_count == 1 && !clocks[0].enabled);
    assert(generic_phy.ops == &zuma_eusb2_ops && platform.dev.data && generic_phy.data);
}
static void off(void)
{
    assert(!repeaters && !clocks[0].enabled && !clocks[1].enabled && !clocks[0].exclusive);
    assert(!state()->hw_started && !state()->repeater_initialized && !state()->ready);
    assert(platform.dev.pm_count == 1);
}
int main(void)
{
    const unsigned long rates[] = {19200000, 20000000, 24000000, 26000000, 48000000};
    const unsigned fsel[] = {0, 1, 2, 3, 2}, fb[] = {368, 352, 288, 263, 288};
    u32 seed = 0;
    fixture(0, 19200000); probe(); assert(!phy_init(&generic_phy));
    pmu_value = 2;
    unsigned before_power = writes;
    assert(phy_power_on(&generic_phy) == -EACCES && !state()->ready && writes == before_power);
    pmu_value = 3;
    assert(phy_power_on(&generic_phy) == -EUCLEAN);
    assert(!phy_exit(&generic_phy)); off();
    for (unsigned r = 0; r < ARRAY_SIZE(rates); r++)
    for (unsigned s = 0; s < 128; s++) {
        seed = seed * 1664525U + 1013904223U;
        fixture(seed, rates[r]); probe();
        assert(zuma_eusb2_ops.set_mode(&generic_phy, PHY_MODE_USB_HOST, 0) == -EOPNOTSUPP);
        assert(!zuma_eusb2_ops.set_mode(&generic_phy, PHY_MODE_USB_DEVICE, 0));
        assert(!phy_init(&generic_phy));
        assert(repeaters == 1 && generic_phy.init_count == 1 && state()->ready);
        assert((words[0] & 0x33) == 2);
        assert((words[1] & 0x471) == (BIT(0) | BIT(10) | fsel[r] << 4));
        assert((words[2] & 0xfff00) == fb[r] << 8);
        assert((words[3] & 0xf00) == (r == 4 ? BIT(8) : 0));
        assert((words[2] & 0x7f) == (seed & 0x7f)); /* Minor0 bias preserved. */
        assert(elapsed == 3548 && writes == 10);
        unsigned before = writes;
        assert(!phy_init(&generic_phy) && generic_phy.init_count == 2 && writes == before);
        assert(!phy_exit(&generic_phy) && generic_phy.init_count == 1 && writes == before);
        assert(!phy_power_on(&generic_phy) && !phy_power_off(&generic_phy));
        assert(!phy_exit(&generic_phy)); off();
        assert((words[0] & 0x33) == 0x33 && !(words[1] & BIT(0)) && words[8] & BIT(6));
        assert(elapsed == 6048);
        zuma_eusb2_remove(&platform);
        assert(zuma_eusb2_init(&generic_phy) == -ENODEV);
        assert(phy_power_on(&generic_phy) == -EUCLEAN);
    }
    const unsigned long unsupported[] = {0, 1, 19200001, 24576000, 38400000, 100000000};
    for (unsigned i = 0; i < ARRAY_SIZE(unsupported); i++) {
        fixture(0xffffffff, unsupported[i]); probe();
        assert(phy_init(&generic_phy) == -EINVAL && !writes && !reads && !repeaters); off();
    }
    for (unsigned stage = 1; stage <= 10; stage++) {
        fixture(0, 19200000); probe_fault = stage;
        assert(zuma_eusb2_probe(&platform) < 0 && !platform.dev.data);
        assert(!writes && !reads && !clocks[0].enabled && !clocks[0].exclusive);
        release_devres();
    }
    for (unsigned bad = 0; bad < 6; bad++) {
        fixture(0, 19200000);
        if (bad == 0) node.domain = false;
        if (bad == 1) platform.dev.pm_domain = NULL;
        if (bad == 2) resource.start = 0x11100000;
        if (bad == 3) resource.end++;
        if (bad == 4) extra_resource = true;
        if (bad == 5) platform.dev.of_node = NULL;
        assert(zuma_eusb2_probe(&platform) == (bad == 1 ? -EPROBE_DEFER : -EINVAL));
        assert(!writes && !reads && !platform.dev.pm_count);
    }
    for (unsigned failure = 0; failure < 5; failure++) {
        fixture(0, 19200000); probe();
        if (failure == 0) fail_clocks = 1;
        if (failure == 1) fail_rate = 1;
        if (failure == 2) pmu_value = 2;
        if (failure == 3) fail_pmu = 1;
        if (failure == 4) fail_repeater_init = 1;
        assert(phy_init(&generic_phy) < 0 && !generic_phy.init_count && !writes && !reads); off();
        fail_clocks = fail_rate = fail_repeater_init = 0; pmu_value = 3; fail_pmu = 0;
        assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();
    }
    /* Accepted write with bad readback must retain uncertainty and unwind. */
    for (unsigned write = 1; write <= 10; write++) {
        fixture(0, 19200000); probe(); fault_write = write; accept_write_error = true;
        assert(phy_init(&generic_phy) == -EIO && !generic_phy.init_count); off();
        assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();
    }
    fixture(0, 19200000); probe(); fault_write = 1;
    assert(phy_init(&generic_phy) == -EIO); off(); /* Rejected state-changing write. */

    for (unsigned first = 1; first <= 10; first++)
    for (unsigned cleanup = 1; cleanup <= 3; cleanup++) {
        fixture(0, 19200000); probe(); fault_write = first;
        second_fault_write = first + cleanup; accept_write_error = true;
        assert(phy_init(&generic_phy) == -EIO && !generic_phy.init_count);
        assert(state()->hw_started && !state()->ready && repeater.init_count == 1);
        assert(clocks[0].enabled && clocks[0].exclusive && platform.dev.pm_count == 1);
        assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();
    }

    /* Failed init cleanup retains one known repeater ref, not another init. */
    fixture(0, 19200000); probe(); fault_write = 4; accept_write_error = true;
    fail_repeater_exit = 1;
    assert(phy_init(&generic_phy) == -EIO && !generic_phy.init_count);
    assert(repeater.init_count == 1 && state()->repeater_initialized && clocks[0].enabled);
    fail_repeater_exit = 0;
    assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();

    for (unsigned boundary = 0; boundary < 5; boundary++) {
        fixture(0, 19200000); probe(); assert(!phy_init(&generic_phy));
        if (boundary < 3) { fault_write = writes + boundary + 1; accept_write_error = true; }
        if (boundary == 3) fail_repeater_exit = 1;
        if (boundary == 4) fail_pmu = pmu_calls + 1;
        unsigned before = writes;
        assert(phy_exit(&generic_phy) < 0 && generic_phy.init_count == 1);
        assert(!state()->ready && clocks[0].enabled && clocks[0].exclusive && platform.dev.pm_count == 1);
        assert(repeater.init_count == 1);
        if (boundary == 4) assert(writes == before);
        /* Model a DWC3 caller ignoring failed exit, then reinitializing. */
        before = writes;
        assert(!phy_init(&generic_phy) && generic_phy.init_count == 2 && writes == before);
        assert(phy_power_on(&generic_phy) == -EUCLEAN && !generic_phy.power_count);
        assert(!phy_exit(&generic_phy) && generic_phy.init_count == 1);
        fail_repeater_exit = 0; fail_pmu = 0;
        assert(!phy_exit(&generic_phy)); off();
    }
    fixture(0, 19200000); probe(); assert(!phy_init(&generic_phy));
    fail_repeater_exit = 1;
    zuma_eusb2_remove(&platform);
    assert(logs && state()->removing && !state()->ready && clocks[0].enabled && repeater.init_count == 1);
    assert(phy_power_on(&generic_phy) == -EUCLEAN);
    release_devres();
    free(allocation);
    printf("{\"cases\":%u,\"passed\":%u,\"boundary\":\"actual provider/core, modeled transport and resources; UBSan\"}\n", cases, cases);
}
