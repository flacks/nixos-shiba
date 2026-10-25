/* Kernel boundaries are modeled; driver and generic-PHY callbacks are actual C. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define GFP_KERNEL 0
#define GPIOD_ASIS 0
#define REGCACHE_NONE 0
#define THIS_MODULE NULL
#define EPROBE_DEFER 517
#define ENOTSUPP 524
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define MODULE_DEVICE_TABLE(a, b)
#define MODULE_DESCRIPTION(x)
#define MODULE_LICENSE(x)
#define module_i2c_driver(d) static void *registered_driver __attribute__((unused)) = &(d)
struct mutex { int locked; };
static void mutex_init(struct mutex *m) { m->locked = 0; }
static void mutex_lock(struct mutex *m) { assert(!m->locked); m->locked = 1; }
static void mutex_unlock(struct mutex *m) { assert(m->locked); m->locked = 0; }
struct device_node { bool supplies[2]; };
struct device { struct device_node *of_node; };
struct i2c_client { struct device dev; void *data; };
struct regulator { int id, count; };
struct gpio_desc { int asserted; };
struct regmap { int unused; };
struct phy;
struct phy_ops { int (*init)(struct phy *); int (*exit)(struct phy *); void *owner; };
struct phy { struct device dev; struct mutex mutex; int init_count, power_count;
             const struct phy_ops *ops; void *data; };
struct phy_provider { int unused; };
struct of_device_id { const char *compatible; };
struct i2c_driver { struct { const char *name; const struct of_device_id *of_match_table;
                            bool suppress_bind_attrs; } driver;
                    int (*probe)(struct i2c_client *); void (*remove)(struct i2c_client *); };
struct regmap_config { int reg_bits, val_bits, max_register, cache_type;
                       bool (*readable_reg)(struct device *, unsigned int);
                       bool (*writeable_reg)(struct device *, unsigned int); };
static struct regulator rails[2] = {{.id=0}, {.id=1}};
static struct gpio_desc reset;
static struct regmap map;
static struct phy generic_phy;
static struct phy_provider provider;
static void *allocation;
static unsigned global, revision = 3, accesses, writes, delays, gpio_changes, logs;
static unsigned elapsed, supply_ready, reset_ready;
static bool have_reset;
static unsigned cases;
static int probe_step, probe_fault;
static int enable_fault = -1, disable_fault = -1, direction_fault;
static bool disable_late;
static unsigned read_calls, write_calls, fault_read, fault_write, fault_read_count = 1;
static bool accepted_error, mismatch, corrupt_readback, connected, physical_enabled, deferred_disable;
static unsigned mismatch_mask = BIT(6);
static unsigned gpio_calls, fault_gpio, fault_gpio_count = 1;
static unsigned reset_assert_time;
static bool accepted_gpio_error;
static const struct regmap_config *map_config;
static bool probe_error(void) { return ++probe_step == probe_fault; }
static void *devm_kzalloc(struct device *d, size_t n, int flags)
{ (void)d; (void)flags; return probe_error() ? NULL : (allocation = calloc(1, n)); }
static struct device_node *of_parse_phandle(struct device_node *n, const char *name, int index)
{ assert(!index); return n->supplies[!strcmp(name, "vdd3v3-supply")] ? n : NULL; }
static void of_node_put(struct device_node *n) { (void)n; }
static struct regulator *devm_regulator_get(struct device *d, const char *name)
{ (void)d; return probe_error() ? ERR_PTR(-EPROBE_DEFER) : &rails[!strcmp(name, "vdd3v3")]; }
static int regulator_enable(struct regulator *r)
{
    assert(!r->count);
    if (enable_fault == r->id) return -EAGAIN;
    r->count++; supply_ready = elapsed; return 0;
}
static int regulator_disable(struct regulator *r)
{
    assert(r->count == 1);
    if (have_reset && reset.asserted && physical_enabled)
        assert(elapsed - reset_assert_time >= 10);
    if (disable_fault == r->id && !disable_late) return -EREMOTEIO;
    r->count--;
    if (disable_fault == r->id) return -EREMOTEIO;
    return 0;
}
static struct gpio_desc *devm_gpiod_get_optional(struct device *d, const char *name, int flags)
{ (void)d; assert(!strcmp(name, "reset") && flags == GPIOD_ASIS);
  return probe_error() ? ERR_PTR(-EPROBE_DEFER) : (have_reset ? &reset : NULL); }
static int gpiod_direction_output(struct gpio_desc *g, int value)
{ if (direction_fault) return -EIO; g->asserted = value; gpio_changes++; return 0; }
static int gpiod_set_value_cansleep(struct gpio_desc *g, int value)
{
    bool error = ++gpio_calls >= fault_gpio && gpio_calls < fault_gpio + fault_gpio_count;
    error = error && fault_gpio;
    if (error && !accepted_gpio_error) return -ETIMEDOUT;
    if (!value) assert(elapsed - supply_ready >= 10); /* t_aRESETB while powered. */
    g->asserted = value; gpio_changes++;
    if (!value) reset_ready = elapsed;
    else reset_assert_time = elapsed;
    return error ? -ETIMEDOUT : 0;
}
static void usleep_range(unsigned low, unsigned high)
{ assert(high >= low); elapsed += low; delays++; }
static struct regmap *devm_regmap_init_i2c(struct i2c_client *c, const struct regmap_config *cfg)
{ (void)c; map_config = cfg; return probe_error() ? ERR_PTR(-EIO) : &map; }
static void check_i2c(void)
{
    assert(rails[0].count == 1 && rails[1].count == 1);
    assert(elapsed - supply_ready >= 3000);
    if (have_reset) assert(!reset.asserted && elapsed - reset_ready >= 3000);
    accesses++;
}
static int regmap_read(struct regmap *m, unsigned reg, unsigned *value)
{
    assert(m == &map && map_config->readable_reg(NULL, reg)); check_i2c();
    read_calls++;
    if (fault_read && read_calls >= fault_read && read_calls < fault_read + fault_read_count)
        return -ENXIO;
    *value = reg == 0xb0 ? revision : global;
    if (corrupt_readback && reg == 0xb2) { *value ^= mismatch_mask; corrupt_readback = false; }
    return 0;
}
static int regmap_write(struct regmap *m, unsigned reg, unsigned value)
{
    assert(m == &map && map_config->writeable_reg(NULL, reg)); check_i2c();
    assert(!(value & ~0x58U)); write_calls++;
    if (write_calls == fault_write && !accepted_error) return -EPIPE;
    global = value; writes++;
    if (mismatch) { corrupt_readback = true; mismatch = false; }
    if (!(value & BIT(6))) physical_enabled = true;
    else if (connected) deferred_disable = true;
    else physical_enabled = false;
    return write_calls == fault_write ? -EPIPE : 0;
}
static int dev_err_probe(struct device *d, int error, const char *format, ...)
{ (void)d; (void)format; logs++; return error; }
static void dev_err(struct device *d, const char *format, ...)
{ (void)d; (void)format; logs++; }
#define dev_warn dev_err
static struct phy *devm_phy_create(struct device *d, struct device_node *n, const struct phy_ops *ops)
{ (void)d; (void)n; generic_phy.ops = ops; return probe_error() ? ERR_PTR(-ENOMEM) : &generic_phy; }
static void phy_set_drvdata(struct phy *p, void *data) { p->data = data; }
static void *phy_get_drvdata(struct phy *p) { return p->data; }
static void i2c_set_clientdata(struct i2c_client *c, void *data) { c->data = data; }
static void *i2c_get_clientdata(struct i2c_client *c) { return c->data; }
static void *of_phy_simple_xlate;
static struct phy_provider *devm_of_phy_provider_register(struct device *d, void *xlate)
{ (void)d; (void)xlate; return probe_error() ? ERR_PTR(-ENOMEM) : &provider; }
static int phy_pm_runtime_get_sync(struct phy *p) { (void)p; return 0; }
static void phy_pm_runtime_put(struct phy *p) { (void)p; }
/* ACTUAL_DRIVER */
/* ACTUAL_PHY_CORE */
static struct device_node node;
static struct i2c_client client;
static void fixture(bool gpio)
{
    free(allocation); allocation = NULL;
    memset(&generic_phy, 0, sizeof(generic_phy));
    memset(&reset, 0, sizeof(reset));
    node = (struct device_node) { .supplies = {true, true} };
    client = (struct i2c_client) { .dev.of_node = &node };
    rails[0].count = rails[1].count = 0;
    global = accesses = writes = delays = gpio_changes = logs = 0;
    elapsed = supply_ready = reset_ready = 0;
    probe_step = probe_fault = direction_fault = 0;
    enable_fault = disable_fault = -1; disable_late = false;
    fault_read = fault_write = read_calls = write_calls = 0; fault_read_count = 1;
    accepted_error = mismatch = corrupt_readback = connected = physical_enabled = deferred_disable = false;
    mismatch_mask = BIT(6);
    gpio_calls = fault_gpio = 0; fault_gpio_count = 1; accepted_gpio_error = false;
    have_reset = gpio; revision = 3; cases++;
}
static void probe(void)
{
    assert(!tusb2e11_probe(&client));
    assert(client.data && generic_phy.data && generic_phy.ops == &tusb2e11_ops);
    assert(!accesses && !writes && !gpio_changes && !rails[0].count && !rails[1].count);
    assert(map_config->reg_bits == 8 && map_config->val_bits == 8);
    assert(map_config->cache_type == REGCACHE_NONE && map_config->max_register == 0xb2);
    for (unsigned reg = 0; reg < 256; reg++) {
        assert(map_config->readable_reg(NULL, reg) == (reg == 0xb0 || reg == 0xb2));
        assert(map_config->writeable_reg(NULL, reg) == (reg == 0xb2));
    }
    assert(tusb2e11_driver.driver.suppress_bind_attrs);
    assert(!strcmp(tusb2e11_of_match[0].compatible, "ti,tusb2e11"));
    assert(!tusb2e11_of_match[1].compatible);
}
static struct tusb2e11 *state(void) { return client.data; }
static void off(void)
{
    assert(!rails[0].count && !rails[1].count);
    assert(state()->supply_state[0] == TUSB2E11_SUPPLY_OFF);
    assert(state()->supply_state[1] == TUSB2E11_SUPPLY_OFF);
}
int main(void)
{
    for (unsigned accepted = 0; accepted < 2; accepted++) {
        fixture(true); probe(); fault_gpio = 1; accepted_gpio_error = accepted;
        assert(phy_init(&generic_phy) == -ETIMEDOUT && !generic_phy.init_count);
        assert(!accesses && reset.asserted); off();
        fixture(true); probe(); fault_gpio = 1; fault_gpio_count = 2; accepted_gpio_error = accepted;
        assert(phy_init(&generic_phy) == -ETIMEDOUT && !generic_phy.init_count);
        assert(!accesses && rails[0].count == 1 && rails[1].count == 1);
        assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();
        fixture(true); probe(); assert(!phy_init(&generic_phy));
        fault_gpio = gpio_calls + 1; accepted_gpio_error = accepted;
        assert(phy_exit(&generic_phy) == -ETIMEDOUT && generic_phy.init_count == 1);
        assert(!state()->port_maybe_enabled && rails[0].count == 1 && rails[1].count == 1);
        assert(!phy_exit(&generic_phy) && !generic_phy.init_count); off();
        fixture(true); probe(); assert(!phy_init(&generic_phy));
        fault_read = read_calls + 1; fault_read_count = 100;
        fault_gpio = gpio_calls + 1; fault_gpio_count = 100; accepted_gpio_error = accepted;
        tusb2e11_remove(&client); /* An errored reset cannot justify dropping rails. */
        assert(rails[0].count == 1 && rails[1].count == 1 && state()->port_maybe_enabled && logs);
    }
    for (unsigned gpio = 0; gpio < 2; gpio++)
    for (unsigned rev = 2; rev <= 3; rev++)
    for (unsigned value = 0; value < 256; value++) {
        fixture(gpio); revision = rev; global = value; probe();
        if (value & BIT(7)) {
            assert(phy_init(&generic_phy) == -EBUSY);
            assert(!writes && !generic_phy.init_count && state()->port_maybe_enabled);
            assert(rails[0].count == 1 && rails[1].count == 1);
            global &= ~BIT(7); /* Model reset completing, not a driver write. */
        }
        assert(!phy_init(&generic_phy));
        assert(generic_phy.init_count == 1 && global == (value & 0x18));
        unsigned previous_accesses = accesses;
        assert(!phy_init(&generic_phy)); /* Core shares the first reference. */
        assert(generic_phy.init_count == 2 && accesses == previous_accesses);
        assert(!phy_exit(&generic_phy));
        assert(generic_phy.init_count == 1 && accesses == previous_accesses);
        assert(!phy_exit(&generic_phy));
        assert(!generic_phy.init_count && global == ((value & 0x18) | BIT(6)));
        off();
        if (gpio) assert(reset.asserted);
        tusb2e11_remove(&client);
        assert(tusb2e11_init(&generic_phy) == -ENODEV);
    }
    for (unsigned rev = 0; rev < 256; rev++) {
        if (rev == 2 || rev == 3) continue;
        fixture(false); revision = rev; probe();
        assert(phy_init(&generic_phy) == -ENODEV);
        assert(!generic_phy.init_count && !writes);
        off(); tusb2e11_remove(&client);
    }
    for (int stage = 1; stage <= 7; stage++) {
        fixture(true); probe_fault = stage;
        assert(tusb2e11_probe(&client) < 0 && !client.data);
        assert(!accesses && !gpio_changes && !rails[0].count && !rails[1].count);
    }
    for (unsigned rail = 0; rail < 2; rail++) {
        fixture(false); node.supplies[rail] = false;
        assert(tusb2e11_probe(&client) == -EINVAL);
        assert(!accesses && !gpio_changes && !rails[0].count && !rails[1].count);
    }
    fixture(true); probe(); direction_fault = 1;
    assert(phy_init(&generic_phy) == -EIO && !accesses);
    off(); direction_fault = 0;
    assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();

    /* Every initial read failure unwinds; failed writes can have taken effect. */
    for (unsigned read = 1; read <= 3; read++) {
        fixture(false); probe(); fault_read = read;
        assert(phy_init(&generic_phy) == -ENXIO && !generic_phy.init_count);
        off(); assert(!state()->port_maybe_enabled);
        assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();
    }
    for (unsigned accepted = 0; accepted < 2; accepted++) {
        fixture(false); global = BIT(6); probe(); fault_write = 1; accepted_error = accepted;
        assert(phy_init(&generic_phy) == -EPIPE && !generic_phy.init_count);
        assert(global & BIT(6)); off();
        assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();
    }
    for (unsigned mask = 1; mask < 256; mask <<= 1) {
        fixture(false); probe(); mismatch = true; mismatch_mask = mask;
        if (mask & 0xd8) assert(phy_init(&generic_phy) == -EIO);
        else { assert(!phy_init(&generic_phy)); assert(!phy_exit(&generic_phy)); }
        off();
    }

    /* Failed init retains known refs until I2C cleanup becomes possible. */
    fixture(false); probe(); fault_read = 3; fault_read_count = 2;
    assert(phy_init(&generic_phy) == -ENXIO && !generic_phy.init_count);
    assert(state()->port_maybe_enabled && rails[0].count == 1 && rails[1].count == 1);
    assert(!phy_init(&generic_phy)); /* Cleanup runs before acquiring new refs. */
    assert(!phy_exit(&generic_phy)); off();

    fixture(false); probe(); fault_write = 1; accepted_error = true; fault_read = 3;
    assert(phy_init(&generic_phy) == -EPIPE && !generic_phy.init_count);
    assert(rails[0].count == 1 && rails[1].count == 1 && state()->port_maybe_enabled);
    assert(!phy_init(&generic_phy) && !phy_exit(&generic_phy)); off();

    for (unsigned failure = 0; failure < 5; failure++) {
        fixture(false); probe(); assert(!phy_init(&generic_phy));
        if (failure == 0) fault_read = read_calls + 1;
        if (failure == 1) { fault_write = write_calls + 1; accepted_error = false; }
        if (failure == 2) { fault_write = write_calls + 1; accepted_error = true; }
        if (failure == 3) mismatch = true;
        if (failure == 4) fault_read = read_calls + 2;
        assert(phy_exit(&generic_phy) < 0 && generic_phy.init_count == 1);
        assert(state()->port_maybe_enabled && rails[0].count == 1 && rails[1].count == 1);
        assert(!phy_exit(&generic_phy) && !generic_phy.init_count); off();
    }
    fixture(false); probe(); assert(!phy_init(&generic_phy)); global |= BIT(7);
    assert(phy_exit(&generic_phy) == -EBUSY && generic_phy.init_count == 1);
    global &= ~BIT(7);
    assert(!phy_exit(&generic_phy)); off();
    for (int rail = 0; rail < 2; rail++) {
        fixture(true); probe(); enable_fault = rail;
        assert(phy_init(&generic_phy) == -EAGAIN && !generic_phy.init_count);
        off(); assert(state()->power_fault && reset.asserted);
        enable_fault = -1;
        unsigned previous_accesses = accesses;
        assert(phy_init(&generic_phy) == -EUCLEAN && accesses == previous_accesses);
        tusb2e11_remove(&client); assert(logs);
    }
    /* Disable can fail before or after consuming this consumer's reference. */
    for (int late = 0; late < 2; late++)
    for (int rail = 0; rail < 2; rail++) {
        fixture(true); probe(); assert(!phy_init(&generic_phy));
        disable_fault = rail; disable_late = late;
        assert(phy_exit(&generic_phy) == -EREMOTEIO && generic_phy.init_count == 1);
        assert(state()->power_fault && state()->supply_state[rail] == TUSB2E11_SUPPLY_UNCERTAIN);
        assert(rails[rail].count == !late && reset.asserted);
        int counts[] = {rails[0].count, rails[1].count};
        disable_fault = -1;
        assert(phy_exit(&generic_phy) == -EUCLEAN && generic_phy.init_count == 1);
        assert(rails[0].count == counts[0] && rails[1].count == counts[1]);
        tusb2e11_remove(&client);
        assert(rails[0].count == counts[0] && rails[1].count == counts[1]);
    }
    for (int late = 0; late < 2; late++) {
        fixture(true); probe(); fault_read = 1; disable_fault = 1; disable_late = late;
        assert(phy_init(&generic_phy) == -ENXIO && !generic_phy.init_count);
        assert(state()->power_fault && state()->supply_state[1] == TUSB2E11_SUPPLY_UNCERTAIN);
        assert(phy_init(&generic_phy) == -EUCLEAN);
        fixture(true); probe(); enable_fault = 1; disable_fault = 0; disable_late = late;
        assert(phy_init(&generic_phy) == -EAGAIN && !generic_phy.init_count);
        assert(state()->power_fault && state()->supply_state[0] == TUSB2E11_SUPPLY_UNCERTAIN);
        assert(phy_init(&generic_phy) == -EUCLEAN);
    }
    for (unsigned gpio = 0; gpio < 2; gpio++) {
        fixture(gpio); probe(); assert(!phy_init(&generic_phy));
        fault_read = read_calls + 1; fault_read_count = 100;
        tusb2e11_remove(&client);
        if (gpio) { off(); assert(reset.asserted); }
        else assert(rails[0].count == 1 && rails[1].count == 1 && logs);
        assert(tusb2e11_init(&generic_phy) == -ENODEV);
    }
    fixture(false); probe(); assert(!phy_init(&generic_phy)); connected = true;
    assert(!tusb2e11_set_disabled(state(), true));
    assert(deferred_disable && physical_enabled && global & BIT(6));
    connected = false; /* Consumer stops link before actual exit. */
    assert(!phy_exit(&generic_phy)); off();

    free(allocation);
    printf("{\"cases\":%u,\"passed\":%u,\"boundary\":\"actual driver + generic PHY core; UBSan\"}\n", cases, cases);
    return 0;
}
