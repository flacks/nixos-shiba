# SPDX-License-Identifier: GPL-2.0-only
"""Run the isolated WLAN enable pulse against GPIO and PMU fault injection."""
from pathlib import Path
import subprocess
import sys
import tempfile

src = (Path(sys.argv[1]) / "drivers/soc/samsung/shiba-wlan-pcie-snapshot.c").read_text()
common = src[src.index("static int shiba_wlan_low("):src.index("#define SHIBA_PHY_ISOLATED")]
trial = src[src.index("static int shiba_power_idle("):src.index("static int shiba_wlan_capture(")]
harness = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#define CONFIG_SHIBA_WLAN_PHY_TEST 1
#define SHIBA_PHY_ISOLATED 0xc0
#define ZUMA_PHY_CTRL_PCIE_GEN3A_1 42
#define GPIO_LINE_DIRECTION_IN 1
#define GPIO_LINE_DIRECTION_OUT 0
#define GPIOD_ASIS 0
#define IS_ERR(d) (!(d))
#define PTR_ERR(d) (-ENODEV)
#define pr_info(...) do { assert(rst.input && en.input && !en.level); reports++; } while (0)
#define pr_err(...) do {} while (0)

struct device { int of_node; } port = {1};
struct gpio_desc { bool claimed, input, level; } rst, en;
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
    if (!fault()) return 0;
    *val |= 1;
    return mode ? 0 : -EIO;
}
static int shiba_wlan_clock_pair(struct device *dev, struct shiba_wlan_clocks *c,
                                struct shiba_wlan_elbi *elbi, bool setup)
{
    assert(dev == &port && c && setup && rst.input && en.input);
    idle++;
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
    assert(++ticks == checks);
}
'''
stub = r'''
static int shiba_wlan_phy_trial(struct device *port, struct gpio_desc *p, struct gpio_desc *e,
                                enum shiba_wlan_action action)
{
    assert(0);
    return -EIO;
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
    en = rst = (struct gpio_desc){.input = true};
    int rc = shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_POWER);
    assert(!rst.claimed && !en.claimed && !en.level && !rst.level);
    if (persistent == 2) assert(!rst.input);
    else assert(rst.input && en.input);
    if (at || persistent) {
        assert(rc < 0 && !reports);
    } else {
        assert(!rc && reports == 1 && idle == 2 && highs == 1 && settle == 1 && off == 1);
        assert(ticks == 20 && checks == 21);
    }
    return steps;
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
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "pulse"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Werror", "-x", "c", "-", "-o", exe],
                   input=harness + common + stub + trial + test, text=True, check=True)
    subprocess.run([exe], check=True)
