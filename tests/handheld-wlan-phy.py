# SPDX-License-Identifier: GPL-2.0-only
"""Run the real one-shot isolation sequence with injected PMU and MMIO faults."""
from pathlib import Path
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
source = (kernel / "drivers/soc/samsung/shiba-wlan-pcie-snapshot.c").read_text()
trial = source[source.index("enum shiba_wlan_action {"):source.index("static int shiba_wlan_capture(")]
assert 'debugfs_create_file("shiba-wlan-phy", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pll", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-phy-state", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-level", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-level-pll", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-input", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-gate", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-source", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-reset", 0200,' in source
elbi = source[source.index("#define SHIBA_APP_LTSSM_ENABLE"):source.index("static bool shiba_wlan_clocks_match")]
elbi_read = source[source.index("static int shiba_wlan_elbi_read"):source.index("static int shiba_wlan_elbi_pair")]
assert "regmap_write(" not in trial
assert all(line.endswith((", udbg);", ", regs->soc);", ", regs->soc + 4);",
                          ", regs->phy + SHIBA_PHY_INPUT);", ", regs->elbi + SHIBA_SOFT_RESET);")) for line in trial.splitlines() if "writel" in line)

model = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#define CONFIG_SHIBA_WLAN_PHY_TEST 1
#define __iomem
#define ZUMA_PHY_CTRL_PCIE_GEN3A_1 0x3ec8
#define ZUMA_PCIE_PHY_BYPASS 1U
#define BIT(n) (1U << (n))
#define GPIO_LINE_DIRECTION_IN 1
#define GPIO_LINE_DIRECTION_OUT 0
#define GPIOD_ASIS 0
#define IORESOURCE_MEM 0x200
#define IS_ERR(x) (!(x))
#define PTR_ERR(x) (-ENODEV)
static char info[5][192];
#define pr_info(...) do { \
    assert(reports < 5 && mapped && !(pmu.value & 1)); \
    snprintf(info[reports++], sizeof(info[0]), __VA_ARGS__); \
} while (0)
static char messages[8][192];
#define pr_err(...) do { \
    assert(errors < 8); \
    snprintf(messages[errors++], sizeof(messages[0]), __VA_ARGS__); \
} while (0)
typedef uint32_t u32;
struct device { int *of_node; } port;
struct platform_device { int unused; } host;
#define to_platform_device(dev) (&host)
struct shiba_wlan_clocks { u32 dummy; };
""" + elbi + r"""
struct regmap { u32 value; } pmu;
struct gpio_desc { int taken; } rst, en;
struct resource { unsigned start, len; } soc = {0x13130000, 0x5000}, dbg = {0x13150000, 0xd000};
#define resource_size(r) ((r)->len)
static unsigned char window[8], status[0x38];
static struct resource phy = {0x13160000, 0x3000};
static unsigned char pma[0xa84];
static unsigned state_words;
static bool input_trial;
static unsigned input_reads;
static bool uses_phy, cycle_trial, level_trial, joint_trial;
static char order[24];
static bool gate_trial, source_trial, reset_trial;
static struct resource ctrl = {0x13120000, 0x2000};
static unsigned char apb[0x3dc];
static unsigned pulse, dwell, ctrl_reads;
static u32 soft;
static unsigned input_writes;
static u32 input, source;
static unsigned steps;
static bool access_lost;
static unsigned pmu_checks;
static u32 level;
static unsigned inject, accesses, level_samples[4];
enum fault {
    OK, CLOCK, RESET, NO_PMU, SOC_RANGE, DBG_RANGE, CLAIM_SOC, CLAIM_DBG, MAP_SOC, MAP_DBG,
    BUSY, BASE_ERR, PIN_CHANGED, SET_ERR, SET_AFTER, NO_LATCH, WRONG_BITS, VERIFY_ERR,
    ALL_ONES, CHANGE, CLEAR_AFTER, CLEAR_ONCE, CLEAR_STUCK, FINAL_ERR, READBACK_ERR,
    LATE_PIN, OTHER_BASE, STALE_STATUS, SECOND_CHANGE,
    PLL_OK, BASE_GATE, BASE_LOCK, BASE_LEVEL, BASE_SOURCE, RECHECK, RADIO,
    NO_GATE, NO_LOCK, LATE_LOCK, LOST_LOCK, BAD_LOCK, LEVEL_CHANGE, SOURCE_CHANGE,
    STOP_READ, STOP_ONCE, STOP_STUCK, LOCK_STUCK, STOP_DRIFT,
    STATE_OK, STATE_OTHER, NO_PHY, PHY_RANGE, PHY_SIZE, CLAIM_PHY, MAP_PHY,
    STATE_BAD, STATE_DRIFT, STATE_RADIO, STATE_SOURCE, STATE_AFTER,
    STATE_PLL_BAD, STATE_PLL_LATE, STATE_PLL_DRIFT,
    INNER_BUSY, INNER_BAD, INNER_LOCK, INNER_AUX, INNER_DRIFT, INNER_FAILED,
    INNER_STUCK, INNER_FINAL, RUN_RADIO, RUN_PMU, RUN_SOURCE, RUN_UNLOCK, END_DRIFT,
    LEVEL_OK, DROP_ON, DROP_OSC, DROP_CLEAR, LEVEL_STUCK, LEVEL_AUX,
    LEVEL_GATE, LEVEL_STATUS, LEVEL_SOURCE, LEVEL_LATE, LEVEL_PMU, LEVEL_LOST, LEVEL_INVALID,
    JOINT_OK, JOINT_INNER, OSC_UNLOCK, OSC_SOURCE, OSC_DRIFT, OSC_RETRY, JOINT_LOST, JOINT_PMU,
    INPUT_DRIFT, INPUT_OK, INPUT_BUSY, INPUT_LOCK, INPUT_LOST, DROP_OPEN, DROP_CLOSE,
    LATE_BUSY, REOPEN, BAD_SOURCE, OSC_REOPEN, RETRY_REOPEN,
    DROP_FIRST, DROP_SELECT, DROP_BACK, DROP_TCXO, STUCK_INPUT, STUCK_SOURCE, SELECT_UNLOCK,
    BASE_TYPE, BASE_NAK, NO_CTRL, CTRL_RANGE, CTRL_SIZE, CLAIM_CTRL, MAP_CTRL,
    TYPE, NAK, ACTIVE, RESET_BUSY,
    RESET_RADIO, RESET_DROP, RESET_STUCK, RESET_DRIFT, RESET_LOCK
};
static enum fault fault;
static unsigned claims, mapped, low, waited, sets, clears, reads, samples, reports, errors;
static unsigned writes, polls, delays;
static u32 gate;
static int shiba_wlan_gpio_layout(int *node) { return node == port.of_node; }
static struct gpio_desc *gpiod_get(struct device *dev, const char *name, int flags)
{
    assert(dev == &port && flags == GPIOD_ASIS);
    struct gpio_desc *d = name ? &en : &rst;
    assert(!d->taken);
    d->taken = 1;
    return d;
}
static void gpiod_put(struct gpio_desc *d)
{
    assert(d->taken && !low && !mapped && !claims);
    d->taken = 0;
}
static int gpiod_direction_output_raw(struct gpio_desc *d, int val)
{
    assert(d == &rst && !val && rst.taken && en.taken && !low);
    low = 1;
    return 0;
}
static void msleep(unsigned ms) { assert(low && ms == 100); waited++; }
static int gpiod_direction_input(struct gpio_desc *d)
{
    assert(d == &rst && low && !mapped && !claims);
    if (fault != BUSY && fault != CLEAR_STUCK) assert(!(pmu.value & 1));
    low = 0;
    return 0;
}
static int shiba_wlan_low(struct gpio_desc *d, int dir)
{
    assert(rst.taken && en.taken && dir == (d == &rst && low ? 0 : 1));
    if (fault == RESET_RADIO && d == &en && ctrl_reads >= 10) return -EBUSY;
    if (fault == STATE_RADIO && d == &en && state_words == 5) return -EBUSY;
    if (fault == RADIO && d == &en && samples == 8) return -EBUSY;
    if (fault == RUN_RADIO && d == &en && writes == 1) return -EBUSY;
    if (d == &en && ((fault == PIN_CHANGED && reads) || (fault == LATE_PIN && clears)))
        return -EBUSY;
    return 0;
}
static int shiba_wlan_clock_pair(struct device *dev, struct shiba_wlan_clocks *clocks,
                                 struct shiba_wlan_elbi *elbi, bool setup)
{
    assert(setup == reset_trial && low && waited == 1 && dev == &port && clocks);
    *elbi = (struct shiba_wlan_elbi){.soft_reset = fault == RESET ? 13 : 15, .device_type = 4};
    if (fault == BASE_TYPE) elbi->device_type = 3;
    if (fault == BASE_NAK) elbi->slv_pend_sel_nak = 1;
    return fault == CLOCK ? -EAGAIN : 0;
}
static struct regmap *exynos_get_pmu_regmap_by_phandle(int *np, const char *prop)
{
    assert(np == port.of_node && !strcmp(prop, "samsung,syscon-phandle"));
    return fault == NO_PMU ? NULL : &pmu;
}
static struct resource *platform_get_resource_byname(struct platform_device *p, int type,
                                                      const char *name)
{
    assert(p == &host && type == IORESOURCE_MEM);
    if (!strcmp(name, "elbi")) {
        assert(reset_trial);
        return fault == NO_CTRL ? NULL : &ctrl;
    }
    if (!strcmp(name, "soc")) return &soc;
    if (!strcmp(name, "phy")) {
        assert(uses_phy);
        return fault == NO_PHY ? NULL : &phy;
    }
    assert(!strcmp(name, "udbg"));
    return &dbg;
}
static int request_mem_region(unsigned base, unsigned len, const char *name)
{
    assert(low && !sets && !strcmp(name, "shiba-wlan-phy"));
    if (!claims) {
        assert(base == 0x13130000 && len == 0x5000);
        if (fault == CLAIM_SOC) return 0;
    } else if (claims == 1) {
        assert(claims == 1 && base == 0x13150000 && len == 0xd000);
        if (fault == CLAIM_DBG) return 0;
    } else if (claims == 3) {
        assert(reset_trial && base == 0x13120000 && len == 0x2000);
        if (fault == CLAIM_CTRL) return 0;
    } else {
        assert(uses_phy && claims == 2 && base == 0x13160000 && len == 0x3000);
        if (fault == CLAIM_PHY) return 0;
    }
    return ++claims;
}
static void release_mem_region(unsigned base, unsigned len)
{
    assert(low && !mapped && claims);
    struct resource *r = claims == 4 ? &ctrl : claims == 3 ? &phy : claims == 2 ? &dbg : &soc;
    assert(base == r->start && len == r->len);
    claims--;
}
static void *ioremap(unsigned base, unsigned len)
{
    assert(low && claims == 2U + uses_phy + reset_trial && !sets);
    if (!mapped) {
        assert(base == 0x13134000 && len == 8);
        if (fault == MAP_SOC) return NULL;
        mapped++;
        return window;
    }
    if (mapped == 3) {
        assert(reset_trial && base == 0x13120000 && len == sizeof(apb));
        if (fault == MAP_CTRL) return NULL;
        mapped++;
        return apb;
    }
    if (mapped == 2) {
        assert(uses_phy && base == 0x13160000 && len == sizeof(pma));
        if (fault == MAP_PHY) return NULL;
        mapped++;
        return pma;
    }
    assert(mapped == 1 && base == 0x1315c700 && len == 0x38);
    if (fault == MAP_DBG) return NULL;
    mapped++;
    return status;
}
static void iounmap(void *ptr)
{
    assert(low && mapped && ptr == (mapped == 4 ? apb : mapped == 3 ? pma : mapped == 2 ? status : window));
    mapped--;
}
static int regmap_update_bits(struct regmap *m, unsigned reg, unsigned mask, unsigned v)
{
    assert(m == &pmu && reg == 0x3ec8 && mask == 1 && v <= 1);
    assert(low && claims == 2U + uses_phy + reset_trial && mapped == claims && en.taken && rst.taken);
    if (v) {
        assert(!sets && !clears && reads == 1 && m->value == 0xc0);
        sets++;
        if (fault == SET_ERR) return -EIO;
        if (fault != NO_LATCH) m->value = fault == STALE_STATUS ? 0xc1 : 1;
        if (fault == WRONG_BITS) m->value |= 0x800;
        return fault == SET_AFTER ? -EIO : 0;
    }
    assert(sets && clears < 2);
    if (joint_trial) {
        if (fault == OSC_REOPEN || fault == RETRY_REOPEN) {
            assert(gate == 0x10141 && level == 0x14 && source == 7 && input == 7);
        } else if (steps && fault != JOINT_LOST && fault != INPUT_LOST &&
            fault != STUCK_INPUT && fault != STUCK_SOURCE && fault != REOPEN && fault != BAD_SOURCE) {
            assert(level == (fault == LEVEL_STUCK ? 0x14 : 0));
            assert(gate == (fault == STOP_STUCK ? 0x10141 : 0x10140));
        }
    } else if (level_trial) {
        assert(gate == 0x10140 || fault == BASE_GATE);
        if (writes) assert(level == (fault == LEVEL_STUCK || fault == LEVEL_LOST ? 0x14 :
                                    fault == LEVEL_AUX ? 0x80 : 0));
    } else if (writes) assert(writes >= 2 && (gate == 0x10140 || fault == STOP_STUCK));
    clears++;
    if (fault == CLEAR_STUCK || (fault == CLEAR_ONCE && clears == 1)) return -EIO;
    m->value = (m->value & ~mask) | 0xc0;
    return fault == CLEAR_AFTER ? -EIO : 0;
}
static int regmap_read(struct regmap *m, unsigned reg, unsigned *v)
{
    assert(m == &pmu && reg == 0x3ec8 && mapped == 2U + uses_phy + reset_trial && low);
    reads++;
    if ((fault == BASE_ERR && reads == 1) || (fault == VERIFY_ERR && reads == 2)
        || (fault == FINAL_ERR && reads == 5) || (fault == READBACK_ERR && reads >= 5))
        return -EIO;
    if (fault == SECOND_CHANGE && reads == 3) m->value |= 0x40;
    *v = m->value;
    if (gate_trial && fault == INPUT_LOST && input_writes && !clears) {
        access_lost = true;
        return -EIO;
    }
    if (joint_trial && steps && (gate_trial ? level != 0 : state_words < 8) && !clears) {
        pmu_checks++;
        if (fault == JOINT_PMU && pmu_checks == inject) return -EIO;
    }
    if (joint_trial && writes == 1 && state_words >= 4 && fault == JOINT_LOST) {
        access_lost = true;
        return -EIO;
    }
    if (fault == LEVEL_LOST && writes == 2) return -EIO;
    if (fault == LEVEL_PMU && writes == 2 && reads == 8) return -EIO;
    if (fault == RUN_PMU && writes == 1) *v = 0xc0;
    return 0;
}
static void usleep_range(int min, int max)
{
    assert(min == 10 && max == 20);
    assert(joint_trial || level_trial || (cycle_trial && (state_words & 1)));
    assert(low && pmu.value == 1 && !clears);
}
static void udelay(int us)
{
    assert(low && sets && !clears);
    if (us == 100) {
        assert(writes == 1 && !polls && !delays);
        delays++;
    } else {
        assert(us == 10);
        if (pulse && source == 0x33) assert(++dwell == pulse - 1);
    }
}
static void writel(u32 value, void *address)
{
    if (joint_trial) {
        assert(mapped == 3U + reset_trial && low && en.taken && rst.taken && pmu.value == 1 && !clears);
        assert(steps < sizeof(order) - 1);
        assert(!access_lost);
        if (address == apb + 0x3a4) {
            assert(reset_trial && source == 0x33 && input == 7 && gate == 0x10141 && level == 0x15);
            assert(ctrl_reads >= 10 && pulse < 4);
            if (!pulse) assert(value == 15 && soft == 15);
            if (pulse == 1) assert(value == 13 && soft == 15);
            if (pulse >= 2) assert(value == 15 && soft == 13 && dwell == pulse - 1);
            order[steps++] = value == 15 ? 'F' : 'D';
            if (pulse < 2 || (fault != RESET_STUCK && !(fault == RESET_DROP && pulse == 2)))
                soft = value;
            pulse++;
            return;
        }
        if (pulse) assert(pulse >= 3 && dwell == pulse - 1);
        if (address == pma + 0x32c || address == window + 4) {
            assert(gate_trial && writes == 1 && gate == 0x10141 && level == 0x15);
            if (address == pma + 0x32c) {
                if (value == 3) {
                    assert(!input_writes && input_reads >= 4 && input == 4 && source == 7);
                    order[steps++] = 'I';
                    if (fault != DROP_OPEN) input = 7;
                } else {
                    assert(!value && input_writes && source == 7);
                    order[steps++] = 'C';
                    if (fault != STUCK_INPUT && (fault != DROP_CLOSE || input_writes > 1))
                        input = 4;
                }
                input_writes++;
            } else {
                assert(source_trial && input == 7);
                if (source == 7 && value == 3) {
                    order[steps++] = 'A';
                    if (fault != DROP_FIRST) source = 3;
                } else if (source == 3 && value == 0x33) {
                    order[steps++] = 'B';
                    if (fault != DROP_SELECT) source = value;
                } else if (source == 0x33 && value == 3) {
                    order[steps++] = 'R';
                    if (fault != STUCK_SOURCE && (fault != DROP_BACK || steps > 6)) source = 3;
                } else {
                    assert(source == 3 && value == 7);
                    order[steps++] = 'T';
                    if (fault != DROP_TCXO || steps > 7) source = 7;
                }
            }
            return;
        }
        if (gate_trial && writes == 1)
            assert(source == 7 && input == 4);
        if (address == window) {
            if (value == 0x15) {
                assert(!steps && !level && gate == 0x10140 && state_words == 2);
                order[steps++] = 'L';
                if (fault != DROP_ON) level = value;
            } else if (value == 0x14) {
                assert(writes == 1 && level == 0x15);
                order[steps++] = 'O';
                if (fault != DROP_OSC && (fault != OSC_RETRY || steps > 3)) level = value;
                if (fault == OSC_REOPEN || fault == RETRY_REOPEN) input = 7;
            } else {
                assert(!value && level && steps && writes != 1);
                order[steps++] = 'Z';
                if (fault != LEVEL_STUCK && (fault != DROP_CLEAR || steps > 5)) level = value;
            }
        } else {
            assert(address == status && level);
            if (!writes) {
                assert(value == 0x10141 && level == 0x15 && steps == 1);
                order[steps++] = 'G';
                if (fault != NO_GATE) gate = value;
            } else {
                assert(value == 0x10140 && writes <= 2 && delays == 1);
                order[steps++] = 'S';
                if (fault != STOP_STUCK && (fault != STOP_ONCE || writes == 2)) gate = value;
            }
            writes++;
        }
        return;
    }
    if (level_trial) {
        assert(address == window && low && en.taken && rst.taken);
        assert(mapped == 2 && pmu.value == 1 && !clears && writes < 4);
        if (!writes) {
            assert(level_samples[0] >= 2 && !level && value == 0x15);
            if (fault != DROP_ON) level = value;
        } else if (value == 0x14) {
            assert(writes == 1 && level == 0x15 && level_samples[1] == 2);
            if (fault != DROP_OSC) level = value;
        } else {
            assert(value == (level & ~0x15U));
            if (fault != LEVEL_STUCK && (fault != DROP_CLEAR || writes > 2)) level = value;
        }
        writes++;
        return;
    }
    assert(address == status && cycle_trial && samples == 8);
    assert(low && en.taken && rst.taken && pmu.value == 1 && mapped == 3 && !clears);
    if (!writes) {
        assert(state_words == 2 && gate == 0x10140 && value == 0x10141);
        if (fault != NO_GATE) gate = value;
    } else {
        assert(value == 0x10140 && writes <= 2 && delays == 1);
        if (fault != STOP_STUCK && (fault != STOP_ONCE || writes == 2)) gate = value;
    }
    writes++;
}
static u32 pll_read(void *p)
{
    if (p == pma + 0xa80) {
        assert(rst.taken && en.taken && reads == 4 + state_words);
        assert(state_words < 6 && state_words / 2 == writes);
        state_words++;
        if (!writes) {
            assert(!polls && gate == 0x10140);
            return fault == INNER_BAD ? ~0U : fault == INNER_BUSY;
        }
        if (writes == 1) {
            assert(gate == 0x10141 && polls >= 2);
            if (fault == INNER_FAILED) return ~0U;
            if (fault == INNER_DRIFT && state_words == 4) return 1;
            if (fault == INNER_AUX) return 2;
            return fault == INNER_LOCK;
        }
        assert(gate == 0x10140 && polls >= 6);
        if (fault == INNER_FINAL && state_words == 6) return ~0U;
        return fault == INNER_STUCK;
    }
    if (p == status) {
        if (!writes && fault == RECHECK && state_words == 2) return gate ^ 2;
        if (writes == 1 && fault == STOP_READ && polls == 4) return ~0U;
        return gate;
    }
    if (p == status + 0x34) {
        if (!writes) return 0;
        assert(writes && delays == 1);
        polls++;
        if (writes > 1) return fault == LOCK_STUCK ? 4 : 0;
        if (fault == BAD_LOCK) return ~0U;
        if (fault == RUN_UNLOCK && state_words == 3) return 0;
        if (fault == NO_LOCK || (fault == LATE_LOCK && polls < 3)) return 0;
        if (fault == INNER_AUX && state_words == 3) return 0xa0d;
        return fault == LOST_LOCK && polls > 1 ? 0 : 4;
    }
    if (p == window) return writes == 1 && fault == LEVEL_CHANGE ? 1 : 0;
    assert(p == window + 4);
    if (writes > 1 && fault == STOP_DRIFT) return 6;
    if (writes == 1 && fault == RUN_SOURCE && state_words == 4) return 3;
    if (writes == 2 && fault == END_DRIFT && state_words == 6) return 3;
    return writes == 1 && fault == SOURCE_CHANGE ? 3 : 7;
}
static u32 readl(void *p)
{
    void *addresses[] = {status, status + 0x34, window, window + 4};
    assert(low && pmu.value == 1 && mapped == 2U + uses_phy + reset_trial && sets == 1 && !clears);
    if (joint_trial) {
        assert(!access_lost);
        assert(++accesses < 240);
        if (pulse) assert(pulse >= 3 && dwell == pulse - 1);
        if (p == apb + 0x54 || p == apb + 0x80 || p == apb + 0x3a0 ||
            p == apb + 0x3a4 || p == apb + 0x3d8) {
            assert(reset_trial && source == 0x33 && input == 7 && level == 0x15 && gate == 0x10141);
            ctrl_reads++;
            if (fault == LEVEL_INVALID && accesses == inject) return ~0U;
            if (p == apb + 0x54) return fault == ACTIVE;
            if (p == apb + 0x3a0) return 0;
            if (p == apb + 0x3a4) return fault == RESET_BUSY ? 13 : soft;
            if (p == apb + 0x80) return fault == TYPE ? 3 : 4;
            return fault == NAK || (fault == RESET_DRIFT && pulse);
        }
        if (fault == LEVEL_INVALID && accesses == inject) return ~0U;
        if (gate_trial && p == pma + 0x32c) {
            input_reads++;
            if (fault == INPUT_DRIFT && input_reads == 4) return 1;
            if (fault == LATE_BUSY && input_reads > 2) return 7;
            if (fault == REOPEN && input_writes == 2 && input_reads > 9) input = 7;
            return input;
        }
        if (p == pma + 0x32c) {
            assert(input_trial && input_reads < 8 && state_words == input_reads);
            assert((steps == (unsigned[]){0, 2, 3, 5}[input_reads / 2]));
            input_reads++;
            if (fault == INPUT_DRIFT && input_reads == inject) return 0;
            if (fault == JOINT_INNER) return (u32[]){4, 3, 2, 0}[state_words / 2];
            return 4;
        }
        if (p == status) return gate;
        if (p == window) {
            if (fault == RETRY_REOPEN && level == 0x14) return ~0U;
            return level;
        }
        if (p == window + 4) {
            if (fault == BASE_SOURCE || (fault == RUN_SOURCE && level == 0x15 && writes == 1)
                || (fault == OSC_SOURCE && level == 0x14 && writes == 1)) return 3;
            if (fault == BAD_SOURCE && source == 0x33) return 0x53;
            return gate_trial ? source : 7;
        }
        if (p == status + 0x34) {
            if (!writes) return 0;
            assert(delays == 1);
            polls++;
            if (fault == SELECT_UNLOCK && source == 0x33) return 0;
            if (writes > 1) return fault == LOCK_STUCK ? 4 : 0;
            if (fault == NO_LOCK || (fault == OSC_UNLOCK && level == 0x14)) return 0;
            return gate & 1 ? 0xa0d : 0;
        }
        assert(p == pma + 0xa80 && state_words < (gate_trial ? 24U : 8U));
        if (fault == JOINT_OK || fault == JOINT_INNER) {
            assert((steps == (unsigned[]){0, 2, 3, 5}[state_words / 2]));
            assert((level == (unsigned[]){0, 0x15, 0x14, 0}[state_words / 2]));
        }
        state_words++;
        if (fault == RESET_LOCK && pulse && source == 0x33) return 1;
        if (fault == INPUT_LOCK && source == 0x33) return 1;
        if (!steps) return fault == INNER_BUSY ? 1 : 0;
        if (fault == OSC_DRIFT && state_words == 6) return 1;
        if (fault == JOINT_INNER && level == 0x15) return 1;
        return !level && fault == INNER_STUCK;
    }
    if (level_trial) {
        assert(p == status || p == status + 0x34 || p == window || p == window + 4);
        assert(!uses_phy && gate == (fault == BASE_GATE ? 0x10141 : 0x10140));
        assert(fault != LEVEL_LOST || writes != 2);
        accesses++;
        if (fault == LEVEL_INVALID && accesses == inject) return ~0U;
        if (p == status) return fault == LEVEL_GATE && writes == 1 ? 0x10141 : gate;
        if (p == status + 0x34)
            return fault == BASE_LOCK || (fault == LEVEL_STATUS && writes == 2) ? 4 : 0;
        if (p == window) {
            if (fault == LEVEL_AUX && writes == 1) level |= 0x80;
            return level;
        }
        if (writes < 4) level_samples[writes]++;
        if (fault == BASE_SOURCE || (fault == LEVEL_SOURCE && writes == 1 && level_samples[1] == 2)
            || (fault == LEVEL_LATE && writes >= 3)) return 3;
        return 7;
    }
    if (uses_phy && !cycle_trial) {
        void *words[] = {pma + 0xc, pma + 0x204, pma + 0x208, pma + 0x580, pma + 0xa80};
        u32 values[] = {10, 3, 255, 10, 2};
        assert(!writes && en.taken && rst.taken);
        if (state_words < 10 && p == words[state_words % 5]) {
            assert(samples == (state_words < 5 ? 4 : 8) && reads == 2 + state_words / 5);
            u32 word = values[state_words++ % 5];
            if (fault == STATE_BAD && state_words == 2) return ~0U;
            if (fault == STATE_DRIFT && state_words == 8) return 0;
            if (fault == STATE_PLL_BAD && state_words == 5) return ~0U;
            if (fault == STATE_PLL_LATE && state_words == 10) return ~0U;
            if (fault == STATE_PLL_DRIFT && state_words == 10) return word ^ 1;
            return fault == STATE_OTHER ? (p == pma + 0xa80) : word;
        }
        assert(samples < 12 && p == addresses[samples % 4]);
        samples++;
        if (p == status) return 0x10140;
        if (p == window + 4)
            return fault == STATE_SOURCE || (fault == STATE_AFTER && samples == 12) ? 3 : 7;
        return 0;
    }
    if (cycle_trial && samples == 8) return pll_read(p);
    assert(reads == 2 + samples / 4 && samples < 8 && p == addresses[samples % 4]);
    samples++;
    if (cycle_trial) {
        if (p == status) return gate;
        if (p == status + 0x34) return fault == BASE_LOCK ? 4 : 0;
        if (p == window) return fault == BASE_LEVEL ? 1 : 0;
        return fault == BASE_SOURCE ? 3 : 7;
    }
    if (fault == ALL_ONES && samples == 3) return ~0U;
    return fault == CHANGE && samples == 6 ? 4 : 0;
}
#define readl_poll_timeout(addr, val, condition, delay, limit) ({ \
    assert((addr) == udbg + 0x34 && delay == 10 && limit == 100000); \
    int err = -ETIMEDOUT; \
    for (int i = 0; i < 4; i++) { \
        (val) = readl(addr); \
        if (condition) { err = 0; break; } \
    } \
    err; \
})
"""
cases = r"""
static void test(enum fault which, int result, unsigned set, unsigned clear, unsigned words)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    fault = which;
    soc.start = 0x13130000 + (fault == SOC_RANGE ? 4 : 0);
    dbg.len = fault == DBG_RANGE ? 0xc000 : 0xd000;
    sets = clears = reads = waited = samples = reports = errors = 0;
    pmu.value = fault == BUSY ? 1 : fault == OTHER_BASE ? 0x400 : 0xc0;
    assert(shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_PHY) == result);
    assert(sets == set && clears == clear && samples == words && waited == 1);
    assert(!rst.taken && !en.taken && !claims && !mapped && !low);
    assert(reports == (result == 0));
    if (fault == CLEAR_STUCK || fault == READBACK_ERR)
        assert(errors == 3 && strstr(messages[0], "isolation restore unconfirmed"));
    else if (fault == CHANGE)
        assert(errors == 2 && strstr(messages[0], "unstable sample") &&
               strstr(messages[1], "samples=2") && strstr(messages[1], "00000000/00000004"));
    else if (fault == NO_LATCH)
        assert(errors == 1 && strstr(messages[0], "readback") &&
               strstr(messages[0], "000000c0/000000c0"));
    else if (fault == ALL_ONES)
        assert(errors == 2 && strstr(messages[0], "first sample") &&
               strstr(messages[1], "samples=1"));
    else if (fault == OK)
        assert(!errors);
    if (fault == BUSY || fault == CLEAR_STUCK) assert(pmu.value == 1);
    else if (fault == OTHER_BASE) assert(pmu.value == 0x400);
    else assert(pmu.value == (fault == WRONG_BITS ? 0x8c0 : 0xc0));
}
static void pll_test(enum fault which, int result, unsigned expected)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    uses_phy = cycle_trial = true;
    fault = which;
    sets = clears = reads = waited = samples = reports = errors = 0;
    state_words = writes = delays = polls = 0;
    gate = fault == BASE_GATE ? 0x10141 : 0x10140;
    pmu.value = 0xc0;
    assert(shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_PLL) == result);
    assert(sets == 1 && clears == 1 && samples == 8 && waited == 1);
    assert(writes == expected && delays == !!expected && polls <= 10);
    assert(!rst.taken && !en.taken && !claims && !mapped && !low && pmu.value == 0xc0);
    assert(reports == (result ? 0 : 2) && !!errors == !!result);
    if (!result) {
        assert(state_words == 6 && gate == 0x10140);
        assert(strstr(info[0], which == INNER_LOCK ? "0a80=00000000/00000001/00000000\n" :
                      which == INNER_AUX ? "0a80=00000000/00000002/00000000\n" :
                      "0a80=00000000/00000000/00000000\n"));
        assert(strstr(info[1], "PHY isolated again"));
    }
    cycle_trial = false;
}
static void level_test(enum fault which, int expected_writes)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    uses_phy = cycle_trial = false;
    level_trial = true;
    fault = which;
    sets = clears = reads = waited = samples = reports = errors = 0;
    accesses = writes = delays = polls = 0;
    memset(level_samples, 0, sizeof(level_samples));
    level = fault == BASE_LEVEL ? 0x14 : 0;
    gate = fault == BASE_GATE ? 0x10141 : 0x10140;
    pmu.value = 0xc0;
    int ret = shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_LEVEL);
    assert(!rst.taken && !en.taken && !claims && !mapped && !low);
    assert(sets == 1 && clears == (fault == CLEAR_ONCE || fault == LEVEL_LOST ? 2U : 1U));
    assert(pmu.value == 0xc0);
    if (fault == LEVEL_LOST) {
        assert(errors == 4 && strstr(messages[0], "level clock restore unconfirmed"));
        assert(strstr(messages[1], "isolation restore unconfirmed"));
    }
    assert(!polls && !delays && waited == 1);
    if (expected_writes >= 0) assert(writes == (unsigned)expected_writes);
    assert((ret < 0) == (which != LEVEL_OK));
    assert(reports == (ret ? 0 : 2) && !!errors == (ret && which != LATE_PIN));
    if (fault == LEVEL_INVALID) assert(accesses >= inject);
    if (!ret) {
        assert(!level && level_samples[1] == 2 && level_samples[2] == 2 && level_samples[3] == 2);
        assert(!strcmp(info[0], "Level clock 00000015/00000014/00000000 source=00000007\n"));
        assert(strstr(info[1], "PHY isolated again"));
    }
    level_trial = false;
}
static void joint_test(enum fault which, const char *sequence)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    bool success = which == JOINT_OK || which == JOINT_INNER;
    fault = which;
    joint_trial = uses_phy = true;
    access_lost = false;
    pmu_checks = 0;
    sets = clears = reads = waited = samples = reports = errors = 0;
    state_words = accesses = steps = writes = polls = delays = 0;
    memset(order, 0, sizeof(order));
    level = 0;
    gate = 0x10140;
    pmu.value = 0xc0;
    input_reads = 0;
    int ret = shiba_wlan_perst_test(&port, &elbi, input_trial ? SHIBA_WLAN_INPUT : SHIBA_WLAN_JOINT);
    assert(!rst.taken && !en.taken && !claims && !mapped && !low);
    assert(pmu.value == 0xc0 && sets == 1 && clears && waited == 1);
    assert(success ? !ret : ret < 0);
    assert(reports == (success ? 2U + input_trial : 0U) && !!errors == !success);
    if (sequence) assert(!strcmp(order, sequence));
    if (which == JOINT_PMU) assert(pmu_checks >= inject);
    if (which == JOINT_LOST) assert(access_lost && strstr(messages[0], "PLL stop unconfirmed"));
    if (which == LEVEL_INVALID) assert(accesses >= inject);
    if (success) {
        assert(state_words == 8 && gate == 0x10140 && !level);
        assert(input_reads == (input_trial ? 8U : 0U));
        if (input_trial)
            assert(!strcmp(info[0], which == JOINT_OK ?
                 "PHY input 032c=00000004/00000004/00000004/00000004\n" :
                 "PHY input 032c=00000004/00000003/00000002/00000000\n"));
        const char *report = info[input_trial];
        assert(strstr(report, "Level PLL gate=00010141 status=00000a0d source=00000007 "));
        assert(strstr(report, "level=00000015/00000014/00000000 "));
        assert(strstr(report, which == JOINT_OK ? "0a80=00000000/00000000/00000000/00000000\n" :
                                                  "0a80=00000000/00000001/00000000/00000000\n"));
    }
    joint_trial = false;
}
static void input_test(enum shiba_wlan_action mode, enum fault which, const char *sequence)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    reset_trial = mode == SHIBA_WLAN_RESET;
    bool success = which == INPUT_OK || (!reset_trial && which == INPUT_LOCK);
    pulse = ctrl_reads = dwell = 0;
    soft = 15;
    ctrl.start = which == CTRL_RANGE ? 0x131b0000 : 0x13120000;
    ctrl.len = which == CTRL_SIZE ? 0x1000 : 0x2000;
    fault = which;
    joint_trial = uses_phy = true;
    access_lost = false;
    gate_trial = true;
    source_trial = mode == SHIBA_WLAN_SOURCE || reset_trial;
    input_reads = input_writes = pmu_checks = 0;
    sets = clears = reads = waited = samples = reports = errors = 0;
    state_words = accesses = steps = writes = polls = delays = 0;
    memset(order, 0, sizeof(order));
    level = 0;
    gate = 0x10140;
    input = fault == INPUT_BUSY ? 0 : 4;
    source = 7;
    pmu.value = 0xc0;
    int ret = shiba_wlan_perst_test(&port, &elbi, mode);
    assert(!rst.taken && !en.taken && !claims && !mapped && !low && pmu.value == 0xc0);
    if (which >= BASE_TYPE && which <= MAP_CTRL) {
        assert(ret < 0 && !sets && !clears && !steps && !pulse && !reports);
        joint_trial = gate_trial = source_trial = reset_trial = false;
        return;
    }
    assert(sets == 1 && clears && waited == 1);
    assert(success ? !ret : ret < 0);
    assert(reports == (success ? 4U + reset_trial : 0) && !!errors == !success);
    assert(soft == (which == RESET_STUCK ? 13U : 15U));
    if (which == RESET_STUCK) assert(strstr(messages[0], "reset release unconfirmed"));
    if (reset_trial && success) {
        assert(pulse == 3 && dwell == 2 && ctrl_reads == 21);
        assert(strstr(info[3], "ELBI 03a4 writes=0f/0d/0f released=0f setup=04/00 0a80=00000000"));
        assert(strstr(info[4], "PHY isolated again"));
    }
    if (sequence) assert(!strcmp(order, sequence));
    if (which == LEVEL_INVALID) assert(accesses >= inject);
    if (which == JOINT_PMU) assert(pmu_checks >= inject);
    if (which == OSC_REOPEN || which == RETRY_REOPEN) {
        assert(strstr(messages[0], "input changed at level shutdown"));
    } else if (which == INPUT_LOST || which == STUCK_INPUT || which == STUCK_SOURCE ||
        which == REOPEN || which == BAD_SOURCE) {
        assert(strstr(messages[0], "input restore unconfirmed"));
        assert(gate == 0x10141 && level == 0x15);
    } else {
        assert(gate == 0x10140 && !level && source == 7 && input == (which == INPUT_BUSY ? 0U : 4U));
    }
    if (success) {
        assert(input_reads >= 12 && input_writes == 2);
        assert(strstr(info[0], reset_trial ? "PHY reset gate 032c=04/07/04 source=" :
                                            "PHY gate 032c=04/07/04 source="));
        assert(strstr(info[0], mode == SHIBA_WLAN_GATE ? "source=07 " : "source=07/03/33/03/07 "));
        assert(strstr(info[1], "PHY input 032c=00000004/00000004/00000004/00000004"));
        assert(strstr(info[2], "Level PLL gate="));
        if (which == INPUT_LOCK) assert(strstr(info[0], "selected=00000001"));
    }
    joint_trial = false;
    gate_trial = source_trial = reset_trial = false;
}
static void state_test(enum fault which, int result, unsigned expected)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    uses_phy = true;
    fault = which;
    phy.start = fault == PHY_RANGE ? 0x131b0000 : 0x13160000;
    phy.len = fault == PHY_SIZE ? 0x2000 : 0x3000;
    sets = clears = reads = waited = samples = reports = errors = 0;
    state_words = writes = delays = polls = 0;
    pmu.value = 0xc0;
    assert(shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_PHY_STATE) == result);
    assert(!rst.taken && !en.taken && !claims && !mapped && !low);
    assert(!writes && !polls && !delays && state_words == expected);
    assert(sets == (which < NO_PHY || which > MAP_PHY));
    assert(clears == (which == CLEAR_ONCE ? 2 : sets));
    assert(pmu.value == 0xc0 && reports == (result ? 0 : 2));
    if (!result) {
        assert(samples == 12);
        assert(!strcmp(info[0], which == STATE_OTHER ?
               "PHY state 000c=00000000 0204=00000000 0208=00000000 0580=00000000 0a80=00000001\n" :
               "PHY state 000c=0000000a 0204=00000003 0208=000000ff 0580=0000000a 0a80=00000002\n"));
        assert(strstr(info[1], "PHY isolated again"));
    }
}
int main(void)
{
    test(CLOCK, -EAGAIN, 0, 0, 0);
    test(RESET, -EBUSY, 0, 0, 0);
    test(NO_PMU, -ENODEV, 0, 0, 0);
    test(SOC_RANGE, -ENODEV, 0, 0, 0);
    test(DBG_RANGE, -ENODEV, 0, 0, 0);
    test(CLAIM_SOC, -EBUSY, 0, 0, 0);
    test(CLAIM_DBG, -EBUSY, 0, 0, 0);
    test(MAP_SOC, -ENOMEM, 0, 0, 0);
    test(MAP_DBG, -ENOMEM, 0, 0, 0);
    test(BUSY, -EBUSY, 0, 0, 0);
    test(OTHER_BASE, -EBUSY, 0, 0, 0);
    test(BASE_ERR, -EIO, 0, 0, 0);
    test(PIN_CHANGED, -EBUSY, 0, 0, 0);
    test(SET_ERR, -EIO, 1, 0, 0);
    test(SET_AFTER, -EIO, 1, 1, 0);
    test(NO_LATCH, -EIO, 1, 0, 0);
    test(STALE_STATUS, -EIO, 1, 1, 0);
    test(SECOND_CHANGE, -EIO, 1, 1, 4);
    test(WRONG_BITS, -EIO, 1, 1, 0);
    test(VERIFY_ERR, -EIO, 1, 1, 0);
    test(ALL_ONES, -EIO, 1, 1, 4);
    test(CHANGE, -EAGAIN, 1, 1, 8);
    test(CLEAR_AFTER, -EIO, 1, 1, 8);
    test(CLEAR_ONCE, -EAGAIN, 1, 2, 8);
    test(CLEAR_STUCK, -EIO, 1, 2, 8);
    test(FINAL_ERR, -EAGAIN, 1, 2, 8);
    test(READBACK_ERR, -EIO, 1, 2, 8);
    test(LATE_PIN, -EBUSY, 1, 1, 8);
    test(OK, 0, 1, 1, 8);
    pll_test(PLL_OK, 0, 2);
    pll_test(LATE_LOCK, 0, 2);
    pll_test(BASE_GATE, -EBUSY, 0);
    pll_test(BASE_LOCK, -EBUSY, 0);
    pll_test(BASE_LEVEL, -EBUSY, 0);
    pll_test(BASE_SOURCE, -EBUSY, 0);
    pll_test(RECHECK, -EAGAIN, 0);
    pll_test(RADIO, -EBUSY, 0);
    pll_test(NO_GATE, -EIO, 2);
    pll_test(NO_LOCK, -ETIMEDOUT, 2);
    pll_test(LOST_LOCK, -EAGAIN, 2);
    pll_test(BAD_LOCK, -EIO, 2);
    pll_test(LEVEL_CHANGE, -EAGAIN, 2);
    pll_test(SOURCE_CHANGE, -EAGAIN, 2);
    pll_test(STOP_READ, -EAGAIN, 2);
    pll_test(STOP_ONCE, -EAGAIN, 3);
    pll_test(STOP_STUCK, -EIO, 3);
    pll_test(LOCK_STUCK, -ETIMEDOUT, 2);
    pll_test(STOP_DRIFT, -EIO, 2);
    pll_test(INNER_BUSY, -EBUSY, 0);
    pll_test(INNER_BAD, -EIO, 0);
    pll_test(INNER_LOCK, 0, 2);
    pll_test(INNER_AUX, 0, 2);
    pll_test(INNER_DRIFT, -EAGAIN, 2);
    pll_test(INNER_FAILED, -EIO, 2);
    pll_test(INNER_STUCK, -EAGAIN, 2);
    pll_test(INNER_FINAL, -EIO, 2);
    pll_test(RUN_RADIO, -EBUSY, 2);
    pll_test(RUN_PMU, -EIO, 2);
    pll_test(RUN_SOURCE, -EAGAIN, 2);
    pll_test(RUN_UNLOCK, -EAGAIN, 2);
    pll_test(END_DRIFT, -EAGAIN, 2);
    state_test(NO_PHY, -ENODEV, 0);
    state_test(PHY_RANGE, -ENODEV, 0);
    state_test(PHY_SIZE, -ENODEV, 0);
    state_test(CLAIM_PHY, -EBUSY, 0);
    state_test(MAP_PHY, -ENOMEM, 0);
    state_test(SET_AFTER, -EIO, 0);
    state_test(VERIFY_ERR, -EIO, 0);
    state_test(SECOND_CHANGE, -EIO, 5);
    state_test(CLEAR_ONCE, -EAGAIN, 10);
    state_test(LATE_PIN, -EBUSY, 10);
    state_test(STATE_SOURCE, -EBUSY, 0);
    state_test(STATE_RADIO, -EBUSY, 5);
    state_test(STATE_BAD, -EIO, 4);
    state_test(STATE_DRIFT, -EAGAIN, 10);
    state_test(STATE_AFTER, -EAGAIN, 10);
    state_test(STATE_PLL_BAD, -EIO, 5);
    state_test(STATE_PLL_LATE, -EIO, 10);
    state_test(STATE_PLL_DRIFT, -EAGAIN, 10);
    state_test(STATE_OK, 0, 10);
    state_test(STATE_OTHER, 0, 10);
    level_test(LEVEL_OK, 3);
    unsigned total = accesses;
    for (inject = 1; inject <= total; inject++) level_test(LEVEL_INVALID, -1);
    level_test(BASE_GATE, 0);
    level_test(BASE_LOCK, 0);
    level_test(BASE_LEVEL, 0);
    level_test(BASE_SOURCE, 0);
    level_test(DROP_ON, 1);
    level_test(DROP_OSC, 3);
    level_test(DROP_CLEAR, 4);
    level_test(LEVEL_STUCK, 4);
    level_test(LEVEL_AUX, 2);
    level_test(LEVEL_GATE, 2);
    level_test(LEVEL_STATUS, 3);
    level_test(LEVEL_SOURCE, 2);
    level_test(LEVEL_LATE, 3);
    level_test(RUN_RADIO, 2);
    level_test(LEVEL_PMU, 3);
    level_test(LEVEL_LOST, 2);
    level_test(CLEAR_ONCE, 3);
    level_test(LATE_PIN, 3);
    printf("WLAN level clock passed restoration, %u bad reads and 18 refusal or cleanup cases.\n", total);
    /* L/G start level and gate, O selects oscillator, S stops PLL, Z restores zero. */
    joint_test(JOINT_OK, "LGOSZ");
    total = accesses;
    unsigned pmu_total = pmu_checks;
    joint_test(JOINT_INNER, "LGOSZ");
    for (inject = 1; inject <= total; inject++) joint_test(LEVEL_INVALID, NULL);
    for (inject = 1; inject <= pmu_total; inject++) joint_test(JOINT_PMU, NULL);
    joint_test(BASE_SOURCE, "");
    joint_test(INNER_BUSY, "");
    joint_test(DROP_ON, "L");
    joint_test(NO_GATE, "LGOSZ");
    joint_test(NO_LOCK, "LGOSZ");
    joint_test(RUN_SOURCE, "LGOSZ");
    joint_test(RUN_RADIO, "LGOSZ");
    joint_test(OSC_UNLOCK, "LGOSZ");
    joint_test(OSC_SOURCE, "LGOSZ");
    joint_test(OSC_DRIFT, "LGOSZ");
    joint_test(OSC_RETRY, "LGOOSZ");
    joint_test(DROP_OSC, "LGOOSZ");
    joint_test(STOP_ONCE, "LGOSSZ");
    joint_test(STOP_STUCK, "LGOSSZ");
    joint_test(LOCK_STUCK, "LGOSZ");
    joint_test(DROP_CLEAR, "LGOSZZ");
    joint_test(LEVEL_STUCK, "LGOSZZ");
    joint_test(INNER_STUCK, "LGOSZ");
    joint_test(JOINT_LOST, "LG");
    joint_test(CLEAR_ONCE, "LGOSZ");
    printf("WLAN joint clock sequence passed both lock states, %u bad MMIO reads, "
           "%u PMU errors and 20 faults.\n", total, pmu_total);
    input_trial = true;
    joint_test(JOINT_OK, "LGOSZ");
    total = accesses;
    pmu_total = pmu_checks;
    joint_test(JOINT_INNER, "LGOSZ");
    for (inject = 1; inject <= total; inject++) joint_test(LEVEL_INVALID, NULL);
    for (inject = 1; inject <= pmu_total; inject++) joint_test(JOINT_PMU, NULL);
    for (inject = 2; inject <= 8; inject += 2) joint_test(INPUT_DRIFT, inject == 2 ? "" : "LGOSZ");
    printf("PHY input passed four unstable pairs, %u MMIO errors and %u PMU errors.\n",
           total, pmu_total);
    input_trial = false;
    input_test(SHIBA_WLAN_GATE, INPUT_OK, "LGICOSZ");
    total = accesses;
    pmu_total = pmu_checks;
    for (inject = 1; inject <= total; inject++) input_test(SHIBA_WLAN_GATE, LEVEL_INVALID, NULL);
    for (inject = 1; inject <= pmu_total; inject++) input_test(SHIBA_WLAN_GATE, JOINT_PMU, NULL);
    printf("PHY gate cycle passed %u MMIO and %u PMU faults.\n", total, pmu_total);
    input_test(SHIBA_WLAN_GATE, INPUT_BUSY, "");
    input_test(SHIBA_WLAN_GATE, DROP_OPEN, "LGICOSZ");
    input_test(SHIBA_WLAN_GATE, DROP_CLOSE, "LGICCOSZ");
    input_test(SHIBA_WLAN_SOURCE, INPUT_OK, "LGIABRTCOSZ");
    total = accesses;
    pmu_total = pmu_checks;
    for (inject = 1; inject <= total; inject++) input_test(SHIBA_WLAN_SOURCE, LEVEL_INVALID, NULL);
    for (inject = 1; inject <= pmu_total; inject++) input_test(SHIBA_WLAN_SOURCE, JOINT_PMU, NULL);
    input_test(SHIBA_WLAN_SOURCE, INPUT_LOCK, "LGIABRTCOSZ");
    input_test(SHIBA_WLAN_SOURCE, INPUT_BUSY, "");
    input_test(SHIBA_WLAN_SOURCE, INPUT_DRIFT, "LGOSZ");
    input_test(SHIBA_WLAN_SOURCE, DROP_OPEN, "LGICOSZ");
    input_test(SHIBA_WLAN_SOURCE, DROP_FIRST, "LGIACOSZ");
    input_test(SHIBA_WLAN_SOURCE, DROP_SELECT, "LGIABTCOSZ");
    input_test(SHIBA_WLAN_SOURCE, SELECT_UNLOCK, "LGIABRTCOSZ");
    input_test(SHIBA_WLAN_SOURCE, DROP_BACK, "LGIABRRTCOSZ");
    input_test(SHIBA_WLAN_SOURCE, DROP_TCXO, "LGIABRTTCOSZ");
    input_test(SHIBA_WLAN_SOURCE, DROP_CLOSE, "LGIABRTCCOSZ");
    input_test(SHIBA_WLAN_SOURCE, INPUT_LOST, "LGI");
    input_test(SHIBA_WLAN_SOURCE, STUCK_INPUT, "LGIABRTCC");
    input_test(SHIBA_WLAN_SOURCE, STUCK_SOURCE, "LGIABRR");
    input_test(SHIBA_WLAN_SOURCE, LATE_BUSY, "LGOSZ");
    input_test(SHIBA_WLAN_SOURCE, REOPEN, "LGIABRTC");
    input_test(SHIBA_WLAN_SOURCE, BAD_SOURCE, "LGIAB");
    input_test(SHIBA_WLAN_SOURCE, OSC_REOPEN, "LGIABRTCO");
    input_test(SHIBA_WLAN_SOURCE, RETRY_REOPEN, "LGIABRTCO");
    printf("PHY input and source restoration passed %u MMIO and %u PMU faults.\n", total, pmu_total);
    input_test(SHIBA_WLAN_RESET, INPUT_OK, "LGIABFDFRTCOSZ");
    total = accesses;
    pmu_total = pmu_checks;
    for (inject = 1; inject <= total; inject++) input_test(SHIBA_WLAN_RESET, LEVEL_INVALID, NULL);
    for (inject = 1; inject <= pmu_total; inject++) input_test(SHIBA_WLAN_RESET, JOINT_PMU, NULL);
    for (enum fault f = BASE_TYPE; f <= MAP_CTRL; f++) input_test(SHIBA_WLAN_RESET, f, "");
    for (enum fault f = TYPE; f <= RESET_RADIO; f++) input_test(SHIBA_WLAN_RESET, f, "LGIABRTCOSZ");
    input_test(SHIBA_WLAN_RESET, SELECT_UNLOCK, "LGIABRTCOSZ");
    input_test(SHIBA_WLAN_RESET, INPUT_LOCK, "LGIABRTCOSZ");
    input_test(SHIBA_WLAN_RESET, RESET_DROP, "LGIABFDFFRTCOSZ");
    input_test(SHIBA_WLAN_RESET, RESET_STUCK, "LGIABFDFFRTCOSZ");
    input_test(SHIBA_WLAN_RESET, RESET_DRIFT, "LGIABFDFRTCOSZ");
    input_test(SHIBA_WLAN_RESET, RESET_LOCK, "LGIABFDFRTCOSZ");
    printf("Controller reset passed %u MMIO and %u PMU faults and 18 targeted cases.\n", total, pmu_total);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "trial"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-x", "c", "-", "-o", exe],
                   input=model + elbi_read + trial + cases, text=True, check=True)
    subprocess.run([exe], check=True)
print("WLAN PHY isolation, four fixed PLL registers and 28 refusal or rollback cases passed.")
print("WLAN PLL cycle passed four lock scenarios and 28 refusal or rollback cases.")
print("WLAN PHY state passed both internal PLL lock states and 18 refusal or rollback cases.")

# Exercise the same log checks without needing the handset's sysfs tree.
report = (Path(__file__).resolve().parents[1] / "tools/shiba-wlan-pcie.sh").read_text()
check = report[:report.index("dt=/sys/firmware/")] + "check_snapshot\n"
isolated = "channel 1 resources verified, PHY isolation enabled"
bypassed = isolated.replace("enabled", "bypassed")
phy = "PHY isolated again, pll=00010140 status=00000000 level=00000000 source=00000007"
pll = "PLL locked, gate=00010141 status=00000004 level=00000000 source=00000007, gate restored"
cycle = pll + ", 0a80=00000000/00000001/00000000"
level = "Level clock 00000015/00000014/00000000 source=00000007"
joint = ("Level PLL gate=00010141 status=00000a0d source=00000007 level=00000015/00000014/00000000 "
         "0a80=00000000/00000001/00000002/00000000")
perst = "PERST input-low, output-low, input-low verified"
gates = "PHY input 032c=00000004/00000004/00000004/00000004"
gate_cycle = "PHY gate 032c=04/07/04 source=07 open=00000000 restored=00000000"
source_cycle = ("PHY gate 032c=04/07/04 source=07/03/33/03/07 open=00000000 "
                "selected=00000001 restored=00000000")
running = joint.replace("00000001", "00000000").replace("00000002", "00000000")
quiet = source_cycle.replace("00000001", "00000000").replace("PHY gate", "PHY reset gate")
reset = "ELBI 03a4 writes=0f/0d/0f released=0f setup=04/00 0a80=00000000"
state = "PHY state 000c=0000000a 0204=00000003 0208=000000ff 0580=0000000a"
extended = state + " 0a80=00000002"
valid = ([isolated], [bypassed], [isolated, perst], [isolated, phy, perst],
         [isolated, pll, phy, perst], [isolated, state, phy, perst],
         [isolated, extended, phy, perst], [isolated, cycle, phy, perst],
         [isolated, level, phy, perst], [isolated, joint, phy, perst],
         [isolated, gates, joint, phy, perst], [isolated, gates[:-1] + "0", joint, phy, perst],
         [isolated, gate_cycle, gates, running, phy, perst],
         [isolated, quiet.replace("reset ", ""), gates, running, phy, perst],
         [isolated, quiet, gates, running, reset, phy, perst],
         [isolated, source_cycle, gates, running, phy, perst])
invalid = ([], [isolated, isolated], [isolated, phy], [isolated, perst, phy],
           [isolated, gate_cycle, gates, running, reset, phy, perst],
           [isolated, quiet, gates, running, phy, perst],
           [isolated, quiet, gates, joint, reset, phy, perst],
           [isolated, source_cycle, gates, running, reset, phy, perst],
           [isolated, quiet, gates, running, reset, perst],
           [isolated, quiet, gates, running, reset, phy],
           [isolated, quiet, gates, running, reset.replace("released=0f", "released=0d"), phy, perst],
           [isolated, quiet, gates, running, reset.replace("04/00", "04/01"), phy, perst],
           [isolated, quiet, gates, running, reset[:-1] + "1", phy, perst],
           [isolated, quiet, gates, reset, running, phy, perst],
           [isolated, gate_cycle, running, phy, perst],
           [isolated, gate_cycle.replace("07/04", "07/07"), gates, running, phy, perst],
           [isolated, gate_cycle, gates, running, phy],
           [isolated, gates, source_cycle, running, phy, perst],
           [isolated, source_cycle, gates[:-1] + "7", running, phy, perst],
           [isolated, source_cycle.replace("33/03/07", "33/07"), gates, running, phy, perst],
           [isolated, source_cycle.replace("00000001", "ffffffff"), gates, running, phy, perst],
           [isolated, gates, phy, perst], [isolated, joint, gates, phy, perst],
           [isolated, gates[:-9], joint, phy, perst],
           [isolated, gates.replace("00000004", "ffffffff", 1), joint, phy, perst],
           [isolated, gates[:-8] + "ffffffff", joint, phy, perst],
           [isolated, gates, joint, phy], [isolated, gates, joint, perst],
           [isolated, joint, phy], [isolated, joint, perst], [isolated, joint, level, phy, perst],
           [isolated, joint, phy.replace("00010140", "00010141"), perst],
           [isolated, joint.replace("00000a0d", "00000a09"), phy, perst],
           [isolated, joint.replace("00000a0d", "ffffffff"), phy, perst],
           [isolated, joint.replace("00000007", "00000033"), phy, perst],
           [isolated, joint.replace("00000001", "ffffffff"), phy, perst],
           [isolated, joint.replace("00000002", "ffffffff"), phy, perst],
           [isolated, joint.replace("00000014", "00000015"), phy, perst],
           [isolated, joint[:-1] + "1", phy, perst],
           [isolated, level, phy], [isolated, level, perst], [isolated, level, pll, phy, perst],
           [isolated, level.replace("/00000000", "/00000014"), phy, perst],
           [isolated, level, phy.replace("source=00000007", "source=00000033"), perst],
           [isolated, level[:-1] + "3", phy, perst],
           [isolated, cycle[:-1], phy, perst], [isolated, cycle, phy],
           [isolated, cycle.replace("00000004", "ffffffff"), phy, perst],
           [isolated, cycle.replace("00000001", "ffffffff"), phy, perst],
           [isolated, cycle.replace("=00000000/", "=00000001/"), phy, perst],
           [isolated, cycle[:-1] + "1", phy, perst],
           [isolated, extended[:-1], phy, perst], [isolated, extended, state, phy, perst],
           [isolated, state + " 0a80=ffffffff", phy, perst],
           [isolated, extended + " 0a80=00000001", phy, perst],
           [isolated, state, perst], [isolated, state, phy], [isolated, pll, state, phy, perst],
           [isolated, state[:-1], phy, perst], [isolated, state, state, phy, perst],
           [isolated, state.replace("000000ff", "ffffffff"), phy, perst],
           [isolated, phy[:-1], perst], [bypassed, phy, perst],
           [isolated, pll, perst], [isolated, pll, phy],
           [isolated, pll.replace("00000004", "00000000"), phy, perst],
           [isolated, pll.replace("00000007", "00000003"), phy, perst],
           [isolated, "channel 1 isolation restore unconfirmed"])
for lines in valid + invalid:
    log = "".join(f"[ 1.0] shiba-wlan-pcie: {line}\n" for line in lines)
    proc = subprocess.run(["sh", "-c", check], text=True, input=log, capture_output=True)
    if lines in valid:
        assert proc.returncode == 0 and proc.stdout == lines[0] + "\n"
    else:
        assert proc.returncode != 0 and not proc.stdout
print("WLAN boot snapshots and complete reset reports accepted, partial reports rejected.")
