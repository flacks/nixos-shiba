#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise Shiba's retained PCIe clock sequence with a simulated PMU."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile


driver = Path(sys.argv[1]) / "drivers/soc/samsung"
header = (driver / "shiba-wlan-link.h").read_text()
source = (driver / "shiba-wlan-pcie-snapshot.c").read_text()


def function(name, text=source):
    match = re.search(r"^static (?:int|bool|void|u32) " + name + r"\([^;]*?\n\{.*?\n\}",
                      text, re.M | re.S)
    assert match, name
    return match[0]


model = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
#define BIT(n) (1U << (n))
#define ZUMA_PHY_CTRL_PCIE_GEN3A_1 0x3ec8
#define SHIBA_PMA_DOWN_BYPASS 0xc1
#define SHIBA_WLAN_SEQUENCE 1
#define __iomem
#define dev_info(dev, ...) ((void)0)
#define dev_err(dev, ...) ((void)0)
#define pr_err(...) ((void)0)
#define CONFIG_SHIBA_RAM_WLAN_RESTART 1
#define udelay(usec) (hw.elapsed += (usec))
#define usleep_range(lo, hi) udelay(lo)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof(*(a)))

struct shiba_phy_io {
    void *map, *soc, *udbg, *phy, *elbi, *pcs;
    bool gating_test;
    u32 retained;
};
struct shiba_phy_pll_trace {
    u32 *input, locked, dbi_cap;
    u32 open, selected, released, before_reset, gating[2];
    bool keep_calibrated, calibrated, gate_pending, down_clocks_restored;
};
struct shiba_wlan_link {
    struct shiba_phy_io regs;
    struct shiba_phy_pll_trace trace;
    u32 gates[4];
};
"""

hardware = r"""
enum fault {
    OK, BAD_PINS, PMU_READ_ERROR, SPLIT_PMU, BAD_SOURCE, BAD_CONTROL,
    LOST_LEVEL, EARLY_WAKE, LOST_REQUEST, NO_LOCK, STALE_PINS, EARLY_ACTIVE, SPLIT_RUNNING,
    SOURCE_DRIFT, LOCK_LOST, STAY_DOWN, FALL_BACK, STALE_AFTER_WAKE,
    BAD_GATE, LOST_LOCK, BAD_CAP, BAD_EQ, CAL_ERROR, CAL_UNDONE,
    DROP_OSC, DROP_CLEAR, DROP_ZERO, STALE_ROLLBACK
};
static struct {
    enum fault fault;
    u32 pmu, level, control, status;
    unsigned int reads, active, writes, requests, phy, dbi, gates;
    unsigned int running, pins, pairs, wake, elapsed, osc, clear, zero;
} hw;
static char soc[8], udbg[0x38], phy[0x1860];

/* The selector must drain the MID write on both paths. Only a retained
 * restart flushes the PLL write and waits before the first PHY access.
 */
enum field { INPUT, INTERNAL, CONTROL, LOCK, LEVEL, SOURCE, FIELDS };
static struct selection {
    bool warm;
    u32 mid, readback, pair[2][FIELDS];
    unsigned int step;
} *selection;

static u32 selector_access(void *p, bool write, u32 value)
{
    struct selection *s = selection;
    unsigned int i = s->step++, prefix = s->warm ? 4 : 3;
    if (i < prefix) {
        assert(p == soc + 4 && !hw.elapsed && !hw.reads && !hw.pins);
        assert(write == (i == 0 || i == 2));
        if (write)
            assert(value == (i == 0 ? 3U : 0x33U));
        return i == 1 ? s->mid : s->readback;
    }
    /* Each pair member starts with fresh pin and PMU checks. */
    void *order[FIELDS] = { phy + 0x32c, phy + 0xa80, udbg, udbg + 0x34, soc, soc + 4 };
    unsigned int n = (i - prefix) / FIELDS, field = (i - prefix) % FIELDS;
    assert(!write && n < 2 && p == order[field]);
    assert(hw.pins == n + 1 && hw.reads == n + 1);
    assert(hw.elapsed == 10 * (n + s->warm));
    return s->pair[n][field];
}

/* Channel 1 power-down clear. No PHY reads or other writes in this phase. */
static const struct { unsigned int offset, value; } wake[] = {
    { 0x00c, 0 }, { 0x928, 0x55 }, { 0x580, 2 }, { 0x208, 0 },
    { 0x1044, 0 }, { 0x1048, 0 }, { 0x104c, 0 }, { 0x1050, 0 }, { 0x185c, 0 },
};

static int regmap_read(void *map, u32 offset, u32 *value)
{
    assert(map == &hw && offset == 0x3ec8);
    hw.reads++;
    if (hw.fault == PMU_READ_ERROR)
        return -EIO;
    *value = hw.pmu;
    if (hw.fault == SPLIT_PMU && hw.reads == 2)
        *value = 0x401;
    if (hw.status && !hw.wake) {
        hw.running++;
        if ((hw.fault == EARLY_ACTIVE && hw.running == 1) ||
            (hw.fault == SPLIT_RUNNING && hw.running == 4))
            *value = 0x401;
    }
    if (hw.wake)
        assert(hw.wake == ARRAY_SIZE(wake) && hw.elapsed >= 10);
    if (hw.fault == FALL_BACK && hw.active)
        *value = hw.pmu = 0x4c1;
    hw.active = *value == 0x401 ? hw.active + 1 : 0;
    return 0;
}

static int shiba_phy_pins(const struct shiba_phy_io *r)
{
    assert(r->map == &hw);
    if (hw.status) {
        hw.pins++;
        if ((hw.fault == STALE_PINS && hw.pins >= 2) ||
            (hw.fault == STALE_AFTER_WAKE && hw.wake) ||
            (hw.fault == STALE_ROLLBACK && hw.osc))
            return -EBUSY;
    }
    return hw.fault == BAD_PINS ? -EBUSY : 0;
}

static u32 readl(void *p)
{
    if (selection)
        return selector_access(p, false, 0);
    if (p == phy + SHIBA_PHY_INPUT || p == phy + SHIBA_PHY_PLL_STATUS) {
        assert(hw.active >= 2 && hw.pins >= 4 && hw.pmu == 0x401 && hw.wake == ARRAY_SIZE(wake));
        assert(hw.status == SHIBA_PLL_LOCK && hw.control == 0x10141 && hw.level == 0x15);
        if (p == phy + SHIBA_PHY_INPUT) {
            hw.phy++;
            return hw.fault == BAD_GATE ? 7 : 4;
        }
        return hw.fault == LOST_LOCK ? 0 : 3;
    }
    if (p == soc)
        return hw.level;
    if (p == soc + 4) {
        if (hw.status && hw.level == 0x15)
            hw.pairs++;
        if (hw.fault == BAD_SOURCE || (hw.fault == SOURCE_DRIFT && hw.pairs == 3))
            return 3;
        return 7;
    }
    if (p == udbg)
        return hw.control;
    assert(p == udbg + 0x34);
    if (hw.fault == LOCK_LOST && hw.pairs == 2)
        return 0;
    return hw.status;
}

static void wake_write(u32 value, void *p)
{
    assert(hw.level == 0x15 && hw.control == 0x10141 && hw.status == SHIBA_PLL_LOCK);
    assert(hw.pmu == 0x4c1 && hw.pins >= 2 && hw.running >= 4 && hw.pairs >= 3);
    assert(hw.wake < ARRAY_SIZE(wake) && p == phy + wake[hw.wake].offset);
    assert(value == wake[hw.wake].value);
    hw.elapsed = 0;
    if (++hw.wake == ARRAY_SIZE(wake) && hw.fault != STAY_DOWN)
        hw.pmu = 0x401;
}

static void writel(u32 value, void *p)
{
    if (selection) {
        selector_access(p, true, value);
        return;
    }
    hw.writes++;
    if (p == soc) {
        if (value == 0x15) {
            assert(!hw.level && hw.reads >= 2 && hw.pmu == 0x4c1);
            assert(!hw.status && hw.control == 0x10140);
            if (hw.fault == EARLY_WAKE)
                hw.pmu = 0x401;
        } else if (value == 0x14) {
            assert(hw.level == 0x15);
            if (++hw.osc == 1 && hw.fault == DROP_OSC)
                return;
        } else {
            assert(!value && hw.level == 0x14 && !hw.status && hw.control == 0x10140);
            if (++hw.zero == 1 && hw.fault == DROP_ZERO)
                return;
        }
        if (hw.fault != LOST_LEVEL)
            hw.level = value;
        return;
    }
    if (p != udbg) {
        wake_write(value, p);
        return;
    }
    if (value == 0x10141) {
        assert(hw.level == 0x15 && hw.reads >= 4 && !hw.requests);
        hw.requests++;
        hw.active = 0; /* Earlier samples cannot qualify the running PLL. */
        if (hw.fault == LOST_REQUEST)
            return;
        hw.status = hw.fault == NO_LOCK ? 0 : SHIBA_PLL_LOCK;
    } else {
        assert(value == 0x10140 && hw.level == 0x14);
        if (++hw.clear == 1 && hw.fault == DROP_CLEAR)
            return;
        hw.status = 0;
    }
    hw.control = value;
}

static int shiba_pll_wait(void *base, bool locked, u32 *status)
{
    *status = readl(base + 0x34);
    return !!(*status & SHIBA_PLL_LOCK) == locked ? 0 : -ETIMEDOUT;
}

/* The hardware becomes accessible only after the request and matched
 * active PMU reads. Treat entry into any of these helpers as an access.
 */
static void accessible(const struct shiba_phy_io *regs)
{
    assert(regs->map == &hw && hw.level == 0x15 && hw.control == 0x10141);
    assert(hw.status == SHIBA_PLL_LOCK && hw.pmu == 0x401 && hw.active >= 2);
    assert(hw.wake == ARRAY_SIZE(wake) && hw.pins >= 4);
}

static int shiba_dbi_cap_read(const struct shiba_phy_io *regs, u32 *word)
{
    accessible(regs);
    assert(hw.phy == 2);
    *word = hw.fault == BAD_CAP && hw.dbi ? 0x44 : 0x40;
    hw.dbi++;
    return 0;
}

static int shiba_dbi_eq_read(const struct shiba_phy_io *regs, u32 cap, u32 *word)
{
    accessible(regs);
    assert(cap == 0x40 || cap == 0x44);
    *word = hw.fault == BAD_EQ ? 0 : 0x2001;
    return 0;
}

static int shiba_gate_cycle(struct shiba_phy_io *regs, const struct shiba_pll_sample *running,
                            struct shiba_phy_pll_trace *t, int action)
{
    accessible(regs);
    assert(hw.dbi == 2 && t->keep_calibrated && t->dbi_cap == 0x40);
    assert(running->control == 0x10141 && action == SHIBA_WLAN_SEQUENCE);
    hw.gates++;
    if (hw.fault == CAL_ERROR)
        return -EIO;
    if (hw.fault != CAL_UNDONE)
        t->calibrated = t->gate_pending = true;
    return 0;
}
"""

# Keep the controller held out of the clock model. Exercise the actual
# reset path separately with the two observed internal PLL baselines.
controller = r"""
#define SHIBA_SOFT_RESET 0x3a4
static unsigned char elbi[0x400];
static unsigned int resets, pll_before, pll_after;
static void controller_write(u32 value, void *addr)
{
    assert(addr == elbi + SHIBA_SOFT_RESET && resets < 3);
    assert(value == (resets == 1 ? 0x0d : 0x0f));
    resets++;
}
static int controller_read(void *addr)
{
    assert(addr == elbi + SHIBA_SOFT_RESET && resets == 3);
    return 0x0f;
}
#define writel controller_write
#define readl controller_read
#define shiba_reset_check(r) (assert((r)->elbi == elbi), 0)
#define shiba_pma_settings_pair(r, s) (assert(!(r)->pcs), 0)
#define shiba_gating_pair(r, w) (assert(!(r)->gating_test), 0)
#define shiba_phy_pll_pair(r, s, w, g) \
    (assert(s), *(w) = resets ? pll_after : pll_before, *(g) = SHIBA_INPUT_OPEN, 0)
"""
controller += function("shiba_controller_reset")
controller += r"""
#undef shiba_phy_pll_pair
#undef writel
#undef readl

static void check_reset(void)
{
    const struct shiba_pll_sample clock = {};
    for (unsigned int warm = 0; warm < 2; warm++) {
        struct shiba_phy_io regs = { .elbi = elbi, .retained = warm ? BIT(10) : 0 };
        u32 expected = warm ? 3 : 0;
        for (unsigned int values = 0; values < 256; values++) {
            struct shiba_phy_pll_trace trace = {
                .open = values & 3, .selected = (values >> 2) & 3,
            };
            pll_before = (values >> 4) & 3;
            pll_after = values >> 6;
            bool ready = trace.open == expected && trace.selected == expected &&
                         pll_before == expected;
            resets = 0;
            int ret = shiba_controller_reset(&regs, &clock, &trace);
            assert(resets == (ready ? 3 : 0));
            assert((ret == 0) == (ready && pll_after == expected));
        }
    }
}
"""

tests = r"""
static struct shiba_wlan_link reset(enum fault fault)
{
    memset(&hw, 0, sizeof(hw));
    hw.fault = fault;
    hw.pmu = 0x4c1;
    hw.control = fault == BAD_CONTROL ? 0x10141 : 0x10140;
    return (struct shiba_wlan_link) {
        .regs = { .map = &hw, .soc = soc, .udbg = udbg, .phy = phy, .retained = BIT(10) }
    };
}

static void exercise_selection(struct selection s, int expected, unsigned int steps)
{
    struct shiba_wlan_link link = reset(OK);
    struct shiba_pll_sample clock = { 0x10141, 4, 0x15, 7 };
    u32 gate = ~0U;
    hw.pmu = s.warm ? 0x401 : 1;
    hw.status = 4;
    link.regs.retained = s.warm ? BIT(10) : 0;
    link.regs.elbi = elbi;
    link.trace.open = s.warm ? 3 : 0;
    link.trace.selected = ~0U;
    selection = &s;
    int ret = shiba_select_pll(&link.regs, &clock, &link.trace, &gate);
    selection = NULL;
    assert(ret == expected && s.step == steps);
    if (ret) {
        /* A split sample must not publish a plausible partial pair. */
        if (ret == -EAGAIN)
            assert(link.trace.selected == ~0U && gate == ~0U);
        return;
    }
    assert(clock.source == 0x33 && gate == 7 && link.trace.selected == s.pair[0][INTERNAL]);
    /* The pair can be stable but wrong. Reset must still enforce the
     * cold and retained baselines before the first controller write.
     */
    resets = 0;
    pll_before = pll_after = link.trace.open;
    ret = shiba_controller_reset(&link.regs, &clock, &link.trace);
    if (link.trace.open == s.pair[0][INTERNAL])
        assert(!ret && resets == 3);
    else
        assert(ret == -EBUSY && !resets);
}

static void check_selector(void)
{
    for (unsigned int warm = 0; warm < 2; warm++) {
        u32 pll = warm ? 3 : 0;
        unsigned int prefix = warm ? 4 : 3, total = prefix + 2 * FIELDS;
        const struct selection good = {
            .warm = warm, .mid = 3, .readback = 0x33,
            .pair = { { 7, pll, 0x10141, 4, 0x15, 0x33 },
                      { 7, pll, 0x10141, 0xa0d, 0x15, 0x33 } },
        };
        struct selection s = good;
        s.mid = 7;
        exercise_selection(s, -EIO, 2);
        if (warm) {
            s = good;
            s.readback = 3;
            exercise_selection(s, -EIO, prefix);
        }
        s = good;
        s.pair[0][INPUT] = s.pair[1][INPUT] = 4;
        exercise_selection(s, -EIO, total);
        for (unsigned int v = 0; v < 4; v++) {
            s = good;
            s.pair[0][INTERNAL] = s.pair[1][INTERNAL] = v;
            exercise_selection(s, 0, total);
        }
        /* Loss of lock or drift in any clock field fails immediately.
         * An internal PLL or gate mismatch needs both samples.
         */
        const u32 bad[FIELDS] = { 4, pll ^ 1, 0x10140, 0, 0x14, 3 };
        for (unsigned int n = 0; n < 2; n++) {
            for (unsigned int k = 0; k < FIELDS; k++) {
                s = good;
                s.pair[n][k] = bad[k];
                exercise_selection(s, -EAGAIN, k < CONTROL ? total : prefix + (n + 1) * FIELDS);
            }
        }
    }
}

int main(void)
{
    check_reset();
    check_selector();
    const u32 refused[] = { 0x401, 0x4c0, 0xc1, 1, 0x6c1, ~0U };
    for (unsigned int i = 0; i < sizeof(refused) / sizeof(*refused); i++) {
        struct shiba_wlan_link link = reset(OK);
        hw.pmu = refused[i];
        assert(shiba_restart_calibrate(&link) < 0);
        assert(!hw.writes && !hw.phy && !hw.dbi);
    }
    struct shiba_wlan_link link = reset(OK);
    link.regs.retained = 0;
    assert(shiba_restart_calibrate(&link) < 0 && !hw.writes);

    for (enum fault f = OK; f <= CAL_UNDONE; f++) {
        link = reset(f);
        int ret = shiba_restart_calibrate(&link);
        if (f == OK) {
            assert(!ret && hw.gates == 1 && hw.writes == 2 + ARRAY_SIZE(wake));
            assert(link.trace.calibrated);
            accessible(&link.regs);
            continue;
        }
        assert(ret < 0 && !link.trace.calibrated);
        if (f <= BAD_CONTROL)
            assert(!hw.writes);
        else if (f == STALE_PINS || f == STALE_AFTER_WAKE)
            assert(hw.level == 0x15 && hw.control == 0x10141 && !hw.osc && !hw.clear);
        else
            assert(hw.writes && !hw.level && !hw.status && hw.control == 0x10140);
        assert(hw.requests == (f > EARLY_WAKE));
        assert(hw.wake == (f >= STAY_DOWN ? ARRAY_SIZE(wake) : 0));
        assert(hw.phy == (f >= BAD_GATE ? 2U : 0U));
        assert(!!hw.dbi == (f >= BAD_CAP));
        assert(hw.gates == (f >= CAL_ERROR));
    }
    link = reset(STALE_ROLLBACK);
    hw.level = 0x15;
    hw.control = 0x10141;
    hw.status = SHIBA_PLL_LOCK;
    assert(shiba_restart_restore(&link.regs) < 0);
    assert(hw.level == 0x14 && hw.osc == 1 && !hw.clear && !hw.zero);
    /* A successful retry recovers the clocks but cannot erase the failure. */
    for (enum fault f = DROP_OSC; f <= DROP_ZERO; f++) {
        link = reset(f);
        hw.level = 0x15;
        hw.control = 0x10141;
        hw.status = SHIBA_PLL_LOCK;
        assert(shiba_restart_restore(&link.regs) == -EAGAIN);
        assert(!hw.level && !hw.status && hw.control == 0x10140);
        assert(hw.osc == 1U + (f == DROP_OSC) && hw.clear == 1U + (f == DROP_CLEAR));
        assert(hw.zero == 1U + (f == DROP_ZERO) && !hw.wake && !hw.phy && !hw.dbi);
    }
    /* Unknown source or PMU state forbids even the rollback writes. */
    for (int i = 0; i < 2; i++) {
        link = reset(i ? BAD_SOURCE : OK);
        hw.level = 0x15;
        hw.control = 0x10141;
        hw.pmu = i ? 0x401 : 0x6c1;
        assert(shiba_restart_restore(&link.regs) < 0 && !hw.writes);
    }
}
"""

gate = function("shiba_gate_cycle")
assert gate.index("shiba_select_pll(") < gate.index("shiba_controller_reset(")
definitions = source[source.index("#define SHIBA_PHY_ISOLATED"):source.index("#define SHIBA_BAR0_BASE")]
sample = source[source.index("struct shiba_pll_sample {"):source.index("struct shiba_phy_io {")]
clocks = [function("shiba_" + name) for name in
          ("pll_gated", "pll_idle", "pll_read", "pll_stop", "pll_enable", "phy_active",
           "phy_pll_pair", "select_pll", "precal_pll")]
restart = [function("shiba_restart_" + name, header) for name in
           ("pair", "clocks", "restore", "wake", "calibrate")]
program = "\n".join([model, definitions, sample, hardware, *clocks, *restart, controller, tests])
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "test"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-x", "c", "-", "-o", exe],
                   input=program, text=True, check=True)
    subprocess.run([exe], check=True)

print("Retained PCIe restart checked PMU and PLL guards, nine PHY writes, clock rollback, "
      "cold and retained source selection and 512 reset cases.")
