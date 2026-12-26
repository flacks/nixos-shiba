# SPDX-License-Identifier: GPL-2.0-only
"""Run the isolated WLAN enable and CLKREQ tests with GPIO, pinctrl and PMU faults."""
from pathlib import Path
import subprocess
import sys
import tempfile

src = (Path(sys.argv[1]) / "drivers/soc/samsung/shiba-wlan-pcie-snapshot.c").read_text()
common = src[src.index("static int shiba_wlan_low("):src.index("#define SHIBA_PHY_ISOLATED")]
trial = src[src.index("static int shiba_power_idle("):src.index("static int shiba_wlan_capture(")]
high = src[src.index("static int shiba_wlan_high("):src.index("static int shiba_phy_enable(")]
provider = (Path(sys.argv[1]) / "drivers/pinctrl/samsung/pinctrl-samsung.c").read_text()
start = provider.index("static const struct shiba_pin_change {")
provider = provider[start:provider.index("#endif", start)]
harness = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#define CONFIG_SHIBA_WLAN_PHY_TEST 1
#define CONFIG_SHIBA_WLAN_RETAIN_TEST 1
#define CONFIG_SHIBA_WLAN_RELEASE_TEST 1
#define BIT(n) (1U << (n))
#define SHIBA_PHY_ISOLATED 0xc0
#define ZUMA_PHY_CTRL_PCIE_GEN3A_1 42
#define GPIO_LINE_DIRECTION_IN 1
#define GPIO_LINE_DIRECTION_OUT 0
#define GPIOD_ASIS 0
#define IS_ERR(d) (!(d))
#define PTR_ERR(d) (-ENODEV)
static char report[160];
#define pr_info(...) do { \
    assert(rst.input && en.input && !en.level); \
    snprintf(report, sizeof(report), __VA_ARGS__); \
    reports++; \
} while (0)
#define pr_err(...) do {} while (0)

struct device { int of_node; } port = {1};
struct gpio_desc { bool claimed, input, level; } rst, en, clk;
static bool mux;
static unsigned int powered;
/* Only the host stub can return with bit 10 retained. Keep the observed
 * value separate from the expected value on both sides of radio shutdown. */
enum retention {
    NORMAL, RETAINED, ORIGINAL_CHECK, STALE_START, PHY_ERROR,
    LOST_HIGH, LOST_LOW, DRIFT_HIGH, DRIFT_LOW,
};
static enum retention scenario;
static unsigned int retained_reads;
static int cycles, post;
static int fields[5], writes, reads, drop;
struct shiba_wlan_elbi { int ltssm_enable, linkdown_reset, soft_reset, device_type, slv_pend_sel_nak; };
struct shiba_wlan_clocks { int unused; };
struct regmap { int unused; } pmu;
static int inject, steps, mode, reports, checks, idle, highs, ticks, settle, off, stuck;
static bool fault(void) { return ++steps == inject; }
static int shiba_wlan_gpio_layout(int node) { return node == port.of_node; }
static struct gpio_desc *gpiod_get(struct device *dev, const char *name, int flags)
{
    struct gpio_desc *pin = name ? &en : &rst;
    assert(dev == &port && flags == GPIOD_ASIS && !pin->claimed);
    if (name) assert(!strcmp(name, "pcie,wlan"));
    if (fault()) return NULL;
    pin->claimed = true;
    return pin;
}
static void gpiod_put(struct gpio_desc *pin)
{
    assert(pin->claimed);
    pin->claimed = false;
}
static int gpiod_get_direction(struct gpio_desc *pin)
{
    assert(pin->claimed);
    return fault() ? (mode ? !pin->input : -EIO) : pin->input;
}
static int gpiod_get_raw_value_cansleep(struct gpio_desc *pin)
{
    assert(pin->claimed);
    if (pin == &clk) {
        assert(!fields[0] && !fields[1] && !fields[2] && !fields[3] && !fields[4]);
        reads++;
        pin->level = !en.level;
    }
    return fault() ? (mode ? !pin->level : -EIO) : pin->level;
}
static int gpiod_direction_output_raw(struct gpio_desc *pin, int high)
{
    assert(rst.claimed && en.claimed && idle == 1);
    if (pin == &rst) assert(!high && !en.input && !en.level);
    if (high) assert(pin == &en && !rst.input && !rst.level && settle && ++highs == 1);
    if (pin == &en && highs && !high && stuck == 1) return -EIO;
    bool fail = fault();
    if (!fail || mode) {
        pin->input = false;
        pin->level = high;
    }
    return fail ? -EIO : 0;
}
static int gpiod_direction_input(struct gpio_desc *pin)
{
    assert(pin->claimed);
    if (pin == &rst) assert(en.input && !en.level);
    if (stuck == 2 && pin == &en) return -EIO;
    bool fail = fault();
    if (!fail || mode) {
        pin->input = true;
        pin->level = false;
    }
    return fail ? -EIO : 0;
}
static struct regmap *exynos_get_pmu_regmap_by_phandle(int node, const char *name)
{
    assert(node == port.of_node && !strcmp(name, "samsung,syscon-phandle"));
    return fault() ? NULL : &pmu;
}
static int regmap_read(struct regmap *map, int reg, unsigned *val)
{
    assert(map == &pmu && reg == ZUMA_PHY_CTRL_PCIE_GEN3A_1 && !rst.input);
    if (en.level) checks++;
    *val = 0xc0;
    if (scenario == STALE_START)
        *val = 0x4c0;
    if (scenario != NORMAL && cycles) {
        assert(!rst.level && !rst.input && !en.input);
        assert(retained_reads++ == !en.level);
        *val = 0x4c0;
        if (scenario == (en.level ? LOST_HIGH : LOST_LOW)) *val &= ~0x400U;
        if (scenario == (en.level ? DRIFT_HIGH : DRIFT_LOW)) *val |= 0x200;
    }
    if (!fault()) return 0;
    *val |= 1;
    return mode ? 0 : -EIO;
}
static int shiba_wlan_clock_pair(struct device *dev, struct shiba_wlan_clocks *c,
                                struct shiba_wlan_elbi *elbi, bool setup)
{
    assert(dev == &port && c && setup);
    if (cycles && en.level) {
        assert(clk.claimed && writes == 5 && !rst.input && !rst.level && !en.input);
        post++;
    } else {
        assert(rst.input && en.input);
        idle++;
    }
    *elbi = (struct shiba_wlan_elbi){0,0,15,4,0};
    if (!fault()) return 0;
    elbi->ltssm_enable = 1;
    return mode ? 0 : -EIO;
}
static void msleep(int ms)
{
    if (ms == 100) {
        assert(!en.input && !en.level && !rst.input && !rst.level);
        settle++;
    } else {
        assert(ms == 30 && (stuck == 1 || !en.level));
        off++;
    }
}
static void usleep_range(int a, int b)
{
    assert(a == 10000 && b == 11000 && !rst.input && !rst.level && !en.input && en.level);
    ticks++;
    assert(ticks + (ticks > 20) == checks);
    if (ticks > 20) assert(mux && writes == 5 && clk.claimed);
}
'''
pins = r'''
#define __free(type)
#define ARRAY_SIZE(x) (sizeof(x)/sizeof(x[0]))
#define ERR_PTR(err) NULL
#define GPIO_ACTIVE_HIGH 0
typedef unsigned u32;
struct device_node { int parent, index; } nodes[] = {{2,0}, {2,1}, {2,2}};
struct gpio_device { int unused; } gdev;
struct gpio_chip { int get_direction, ngpio; const char *label; struct device *parent; };
struct device parent = {2};
#define samsung_gpio_get_direction 4
static struct gpio_chip gc = {4, 6, "gph3", &parent};
static struct gpio_device *gpiod_to_gpio_device(struct gpio_desc *d)
{
    assert(d == &rst && d->claimed);
    return &gdev;
}
static struct gpio_chip *gpiod_to_chip(struct gpio_desc *d)
{
    assert(d->claimed && (d == &rst || d == &clk));
    return &gc;
}
static struct gpio_desc *gpio_device_get_desc(struct gpio_device *g, int offset)
{
    assert(g == &gdev && (offset == 0 || offset == 4));
    if (fault()) return NULL;
    return offset ? &en : &rst;
}
static bool gpiochip_line_is_irq(struct gpio_chip *g, int offset)
{
    assert(g == &gc && offset == 1);
    return fault();
}
static struct device_node *of_parse_phandle(int p, const char *key, int index)
{
    assert(p == 1 && !strcmp(key,"pinctrl-0") && index >= 0 && index < 3);
    return fault() ? NULL : &nodes[index];
}
static int of_property_count_strings(struct device_node *np, const char *name)
{
    assert(!strcmp(name, "samsung,pins"));
    return fault() ? 2 : 1;
}
static int of_property_read_string(struct device_node *np, const char *name, const char **out)
{
    const char *pins[] = {"gph3-1","gph3-0","gph3-4"};
    assert(!strcmp(name, "samsung,pins"));
    *out = fault() ? "gph3-2" : pins[np->index];
    return 0;
}
static int of_property_read_u32(struct device_node *np, const char *name, u32 *out)
{
    int i = np->index;
    if (!strcmp(name, "samsung,pin-function")) *out = i ? 1 : 2;
    else if (!strcmp(name, "samsung,pin-drv")) *out = i == 2 ? 0 : 3;
    else {
        assert(i != 1 && !strcmp(name, "samsung,pin-pud"));
        *out = i ? 0 : 3;
    }
    if (fault()) *out = 15;
    return 0;
}
static bool of_property_present(struct device_node *np, const char *name)
{
    assert(np->index == 1 && !strcmp(name,"samsung,pin-pud"));
    return fault();
}
static struct gpio_desc *gpiochip_request_own_desc(struct gpio_chip *g, int pin, const char *name,
                                                   int flags, int dir)
{
    assert(g == &gc && pin == 1 && !flags && dir == GPIOD_ASIS && !clk.claimed);
    assert(mux && en.claimed && rst.claimed && !strcmp(name,"shiba-clkreq"));
    if (fault()) return NULL;
    clk.claimed = true;
    return &clk;
}
static void gpiochip_free_own_desc(struct gpio_desc *d)
{
    assert(d == &clk && clk.claimed && rst.claimed && en.claimed && !en.level);
    clk.claimed = false;
}
struct pinctrl_dev { int unused; } ctl;
struct drvdata { struct pinctrl_dev *pctl_dev; } drv = {&ctl};
struct samsung_pin_bank { struct drvdata *drvdata; unsigned pin_base; } bank = {&drv, 64};
static struct samsung_pin_bank *gpiochip_get_data(struct gpio_chip *g)
{
    assert(g == &gc && clk.claimed);
    return &bank;
}
enum pincfg_type { PINCFG_TYPE_FUNC, PINCFG_TYPE_DAT, PINCFG_TYPE_PUD, PINCFG_TYPE_DRV };
#define PINCFG_PACK(type, value) (((value) << 8) | (type))
#define PINCFG_UNPACK_VALUE(cfg) ((cfg) >> 8)
static const int line[] = {1,1,1,0,4}, type[] = {0,2,3,3,2};
static const int original[] = {0,1,0,0,1}, selected[] = {2,3,3,3,0};
static int field(struct pinctrl_dev *dev, int pin, unsigned long cfg)
{
    assert(dev == &ctl && clk.claimed && en.claimed && rst.claimed);
    for (int i = 0; i < 5; i++)
        if (pin == 64 + line[i] && (cfg & 255) == type[i]) return i;
    assert(0);
}
static int samsung_pinconf_get(struct pinctrl_dev *dev, int pin, unsigned long *cfg)
{
    int i = field(dev, pin, *cfg);
    bool fail = fault();
    *cfg = PINCFG_PACK(type[i], fail ? 15 : fields[i] ? selected[i] : original[i]);
    return fail && !mode ? -EIO : 0;
}
static int samsung_pinconf_set(struct pinctrl_dev *dev, int pin, unsigned long *cfg, int count)
{
    int i = field(dev, pin, *cfg), value = PINCFG_UNPACK_VALUE(*cfg);
    assert(count == 1 && en.level && !rst.input && !rst.level && ticks >= 20);
    assert(value == (fields[i] ? original[i] : selected[i]));
    if (!inject && !stuck && !drop) assert(i == (writes < 5 ? writes : 9-writes));
    if (stuck == i+3 && fields[i]) return -EIO;
    if (++writes == drop) return 0;
    bool fail = fault();
    if (!fail || mode) fields[i] ^= 1;
    return fail ? -EIO : 0;
}
'''
stub = r'''
static const struct {
    const char *name;
    enum shiba_wlan_action request, inner;
} trials[] = {
    {"CLKREQ", SHIBA_WLAN_CLKREQ, SHIBA_WLAN_OBSERVE},
    {"powered source", SHIBA_WLAN_POWERED_SOURCE, SHIBA_WLAN_SOURCE},
    {"powered reset", SHIBA_WLAN_POWERED_RESET, SHIBA_WLAN_RESET},
    {"powered calibration", SHIBA_WLAN_POWERED_CAL, SHIBA_WLAN_CAL},
    {"powered sequence", SHIBA_WLAN_POWERED_SEQUENCE, SHIBA_WLAN_SEQUENCE},
};
static enum shiba_wlan_action powered_action = SHIBA_WLAN_RETAIN;
static int shiba_wlan_phy_trial(struct device *dev, struct gpio_desc *p, struct gpio_desc *e,
                                struct gpio_desc *c, enum shiba_wlan_action action)
{
    assert(powered && dev == &port);
    assert(action == (scenario == NORMAL || scenario == ORIGINAL_CHECK ? trials[powered].inner : powered_action));
    assert(c == &clk && p == &rst && e == &en && clk.claimed && rst.claimed && en.claimed);
    assert(!rst.input && !rst.level && !en.input && en.level && ticks == 32 && checks == 34);
    for (int i = 0; i < 5; i++) assert(fields[i]);
    assert(!cycles && !post && writes == 5);
    cycles++;
    if (scenario == PHY_ERROR) return -EIO;
    return fault() ? -EIO : 0;
}
'''
test = r'''
static int run(int at, int kind, int persistent)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    inject = at;
    mode = kind;
    stuck = persistent;
    steps = reports = checks = idle = highs = ticks = settle = off = 0;
    memset(fields, 0, sizeof(fields));
    cycles = post = writes = reads = 0;
    retained_reads = 0;
    en = rst = (struct gpio_desc){.input = true};
    enum shiba_wlan_action action = mux ? trials[powered].request : SHIBA_WLAN_POWER;
    if (scenario != NORMAL && scenario != ORIGINAL_CHECK) action = powered_action;
    int rc = shiba_wlan_perst_test(&port, &elbi, action);
    assert(!clk.claimed);
    for (int i = 0; i < 5; i++) assert(fields[i] == (persistent == i+3));
    assert(!rst.claimed && !en.claimed && !en.level && !rst.level);
    if (persistent == 2) assert(!rst.input);
    else assert(rst.input && en.input);
    if (scenario != NORMAL && scenario != RETAINED) {
        assert(!at && !persistent && !drop && !reports && off == 1);
        assert(rc == (scenario == PHY_ERROR ? -EIO : -EBUSY));
        assert(cycles == (scenario != STALE_START));
        assert(highs == cycles);
        unsigned expected = scenario == PHY_ERROR || scenario == STALE_START ? 0 :
                            scenario == LOST_LOW || scenario == DRIFT_LOW ? 2 : 1;
        assert(retained_reads == expected);
    } else if (at || persistent || drop) {
        assert(rc < 0 && !reports);
    } else {
        assert(!rc && reports == 1 && idle == 2 && highs == 1 && settle == 1 && off == 1);
        if (scenario == RETAINED) {
            assert(retained_reads == 2);
            if (powered_action == SHIBA_WLAN_RELEASE)
                assert(!strcmp(report, "Powered release CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_MODE)
                assert(!strcmp(report, "Powered mode CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_LINKDOWN)
                assert(!strcmp(report, "Powered linkdown CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_PENDING)
                assert(!strcmp(report, "Powered pending CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_QCH)
                assert(!strcmp(report, "Powered qch CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_MNAK)
                assert(!strcmp(report, "Powered mnak CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_LINK_STATE)
                assert(!strcmp(report, "Powered link-state CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_TRAIN)
                assert(!strcmp(report, "Powered train CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_ROUTE)
                assert(!strcmp(report, "Powered route CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_ID)
                assert(!strcmp(report, "Powered id CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_HEADER)
                assert(!strcmp(report, "Powered header CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_INVENTORY)
                assert(!strcmp(report, "Powered inventory CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_CAPS)
                assert(!strcmp(report, "Powered caps CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_ROM)
                assert(!strcmp(report, "Powered rom CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_ROM_SIZE)
                assert(!strcmp(report, "Powered rom-size CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_EXTCFG)
                assert(!strcmp(report, "Powered extcfg CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_EXTCAPS)
                assert(!strcmp(report, "Powered extcaps CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_PCIE_CTL)
                assert(!strcmp(report, "Powered pcie-ctl CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_PCI_READ)
                assert(!strcmp(report, "Powered pci-read CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_PME)
                assert(!strcmp(report, "Powered pme CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_SELECTOR)
                assert(!strcmp(report, "Powered selector CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_PAGE)
                assert(!strcmp(report, "Powered page CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_CHIPID)
                assert(!strcmp(report, "Powered chipid CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_EROM)
                assert(!strcmp(report, "Powered erom CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_OOBR)
                assert(!strcmp(report, "Powered oobr CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_COREINFO)
                assert(!strcmp(report, "Powered coreinfo CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_EROM1)
                assert(!strcmp(report, "Powered erom1 CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_EROM2)
                assert(!strcmp(report, "Powered erom2 CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_EROM2_CORES)
                assert(!strcmp(report, "Powered erom2-cores CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_OOBR_CORES)
                assert(!strcmp(report, "Powered oobr-cores CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_BARS)
                assert(!strcmp(report, "Powered bars CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_ASSIGN)
                assert(!strcmp(report, "Powered assign CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_LAYOUT)
                assert(!strcmp(report, "Powered layout CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_DECODE)
                assert(!strcmp(report, "Powered decode CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else if (powered_action == SHIBA_WLAN_WINDOWS)
                assert(!strcmp(report, "Powered windows CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
            else assert(!strcmp(report, "Powered retain CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000004c0\n"));
        } else assert(strstr(report, "pmu=000000c0"));
        assert(cycles == !!powered && post == !!powered);
        if (mux) assert(ticks == 32 && checks == 34 + !!powered && writes == 10 && reads == 4);
        else assert(ticks == 20 && checks == 21 && !writes && !reads);
    }
    return steps;
}
static int exercise_mux(void)
{
    drop = 0;
    int count = run(0, 0, 0);
    for (int i = 1; i <= count; i++) {
        run(i, 0, 0);
        run(i, 1, 0);
    }
    for (int i = 1; i <= 7; i++) run(0, 0, i);
    for (drop = 1; drop <= 10; drop++) run(0, 0, 0);
    drop = 0;
    return count * 2;
}
int main(void)
{
    int count = run(0, 0, 0);
    for (int i = 1; i <= count; i++) {
        run(i, 0, 0);
        run(i, 1, 0);
    }
    run(0, 0, 1);
    run(0, 0, 2);
    printf("WLAN enable under PERST passed %d single faults and two stuck shutdowns.\n", count*2);
    mux = true;
    for (powered = 0; powered < ARRAY_SIZE(trials); powered++) {
        int faults = exercise_mux();
        printf("WLAN %s passed %d single faults, ten dropped writes and seven stuck shutdowns.\n",
               trials[powered].name, faults);
    }
    powered = ARRAY_SIZE(trials) - 1;
    assert(trials[powered].request == SHIBA_WLAN_POWERED_SEQUENCE);
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN retained-bit power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_RELEASE;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN release power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_MODE;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN mode power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_LINKDOWN;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN link-down power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_PENDING;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN transfer-pending sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_QCH;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN Q-channel sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_MNAK;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN master NAK sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_LINK_STATE;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN link state sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_TRAIN;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN training power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_ROUTE;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN route power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_ID;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN id power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_HEADER;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN header power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_INVENTORY;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN inventory power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_CAPS;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN caps power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_ROM;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN rom power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_ROM_SIZE;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN rom-size power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_EXTCFG;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN extcfg power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_EXTCAPS;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN extcaps power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_PCIE_CTL;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN pcie-ctl power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_PCI_READ;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN pci-read power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_PME;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN pme power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_SELECTOR;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN selector power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_PAGE;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN page power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_CHIPID;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN chipid power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_EROM;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN erom power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_OOBR;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN oobr power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_COREINFO;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN coreinfo power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_EROM1;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN erom1 power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_EROM2;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN erom2 power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_EROM2_CORES;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN erom2-cores power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_OOBR_CORES;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN oobr-cores power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_BARS;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN bars power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_ASSIGN;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN assign power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_LAYOUT;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN layout power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_DECODE;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN decode power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
    powered_action = SHIBA_WLAN_WINDOWS;
    for (scenario = ORIGINAL_CHECK; scenario <= DRIFT_LOW; scenario++)
        run(0, 0, 0);
    scenario = RETAINED;
    printf("WLAN windows power sequence passed seven refusals, %d faults, ten drops and seven stuck cases.\n",
           exercise_mux());
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "pulse"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Werror", "-x", "c", "-", "-o", exe],
                   input=harness + pins + provider + common + high + stub + trial + test,
                   text=True, check=True)
    subprocess.run([exe], check=True)
