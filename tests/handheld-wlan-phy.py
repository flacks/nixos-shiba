# SPDX-License-Identifier: GPL-2.0-only
"""Run the real one-shot isolation sequence with injected PMU and MMIO faults."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import re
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
assert 'debugfs_create_file("shiba-wlan-pma-down", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pma-cal", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pma-l2", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pma-exit", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pma-gating", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-dbi-cap", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-dbi-eq", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pma-eq", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pma-l2-hold", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pma-sequence", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-power", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-clkreq", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-powered-source", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-powered-reset", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-powered-cal", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-powered-sequence", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-retain", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-release", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-mode", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-linkdown", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pending", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-qch", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-mnak", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-root-port", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-port-cal", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-port-timing", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-link-state", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-train", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-route", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-id", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-header", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-inventory", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-caps", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-rom", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-rom-size", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-extcfg", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-extcaps", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-l1ss", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pcie-ctl", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-rcb", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-ep-intx", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-common-clock", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-retrain", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pci-read", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pci-ext", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pci-vc", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pme", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-selector", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-page", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-chipid", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-erom", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-oobr", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-coreinfo", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-erom1", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-erom2", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-erom2-cores", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-oobr-cores", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-bars", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-assign", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-layout", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-decode", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-atu-stage", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-atu-toggle", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-bridge-mem", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-bridge-size", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-bridge-serr", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-bridge-rrs", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-bridge-intx", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-root-setup", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-root-scan", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-ep-scan", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-live-scan", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-claim", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-match", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-owned-layout", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-owned-decode", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-owned-chipid", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-live-config", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-windows", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-bridge", 0200,' in source
assert 'debugfs_create_file("shiba-wlan-pma-eq-cycle", 0200,' in source
pma = (kernel / "drivers/soc/samsung/shiba-wlan-pma.h").read_text()
# Fixed entries from GS 057ab18a9cc0. The read-modify-write is checked at runtime.
fixed = [(int(o, 16), int(v, 16)) for o, v in re.findall(r"{ (0x\w+), (0x\w+) }", pma)]
values = ",".join(f"{o:04x}={v:x}" for o, v in fixed)
assert len(fixed) == 82
assert hashlib.sha256(values.encode()).hexdigest() == "ff234983bd1ecb507aa350b1db962d97be0910ed2d68fdcfe0b760e2bedc89e4"
sys.path.insert(0, str(Path(__file__).parent / "wlan-reference"))
from reset_trace import PROGRAM
program = ", ".join(("pma" if s[0] == "P" else "pcs") + " + 0x" + s[1:] for s in PROGRAM.split())
elbi = source[source.index("#define SHIBA_APP_LTSSM_ENABLE"):source.index("static bool shiba_wlan_clocks_match")]
elbi_read = source[source.index("static int shiba_wlan_elbi_read"):source.index(
    "#ifdef CONFIG_SHIBA_WLAN_RELEASE_TEST", source.index("return s->slv_pend_sel_nak"))]
assert "regmap_write(" not in trial
assert all(line.endswith((", udbg);", ", regs->soc);", ", regs->soc + 4);",
                          ", regs->phy + SHIBA_PHY_INPUT);", ", regs->elbi + SHIBA_SOFT_RESET);"))
           or line.strip() in ("writel(SHIBA_GEN3_TARGET, regs->dbi_eq);", "writel(SHIBA_GEN3_IDLE, regs->dbi_eq);",
                               "writel(value, regs->dbi_cap + (offset - PCI_CAPABILITY_LIST));",
                               "writel(SHIBA_MODE_TARGET, regs->elbi + SHIBA_EXIT_MODE);",
                               "writel(SHIBA_LINKDOWN_MANUAL, regs->elbi + SHIBA_LINKDOWN_RST_CTRL_SEL);",
                               "writel(0, regs->elbi + SHIBA_LINKDOWN_RST_CTRL_SEL);",
                               "writel(1, regs->elbi + SHIBA_APP_XFER_PENDING);",
                               "writel(0, regs->elbi + SHIBA_APP_XFER_PENDING);",
                               "writel(0, regs->elbi + SHIBA_QCH_SEL);",
                               "writel(SHIBA_QCH_IDLE, regs->elbi + SHIBA_QCH_SEL);",
                               "writel(1, regs->elbi + SHIBA_MSTR_PEND_SEL_NAK);",
                               "writel(0, regs->elbi + SHIBA_MSTR_PEND_SEL_NAK);",
                               "writel(1, regs->elbi + SHIBA_APP_LTSSM_ENABLE);",
                               "writel(0, regs->elbi + SHIBA_APP_LTSSM_ENABLE);",
                               "writel(SHIBA_CFG_BUSES, regs->bridge + PCI_PRIMARY_BUS);",
                               "writel(0, regs->bridge + PCI_PRIMARY_BUS);",
                               "writel(page, addr);",
                               "writel(t->selector[0], addr);",
                               "writel(~0U, addr);", "writel(saved, addr);",
                               "writel(PCI_ROM_ADDRESS_MASK, addr);", "writel(t->rom[0], addr);",
                               "writel(shiba_bar_targets[count], addr);", "writel(t->header[4 + i], addr);",
                               "writel(BIT(31), ctrl);", "writel(0, ctrl);",
                               "writel(target, addr);", "writel(probe, addr);",
                               "writel(idle, addr);", "writel(value, base + i * sizeof(u32));",
                               "writel(shiba_cfg_idle[i], addr);",
                               "writel(shiba_cfg_live[i], addr);",
                               "writel(0, regs->elbi + SHIBA_EXIT_MODE);")
           for line in trial.splitlines() if "writel" in line)

model = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <linux/pci_regs.h>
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
static char info[104][192];
#define pr_info(...) do { \
    assert(reports < ARRAY_SIZE(info) && mapped && !(pmu.value & 1)); \
    snprintf(info[reports++], sizeof(info[0]), __VA_ARGS__); \
} while (0)
static char messages[28][192];
#define pr_err(...) do { \
    assert(errors < ARRAY_SIZE(messages)); \
    snprintf(messages[errors++], sizeof(messages[0]), __VA_ARGS__); \
} while (0)
typedef uint32_t u32;
struct fake_driver { const char *name; };
struct device { struct device_node *of_node; struct fake_driver *driver; } port;
struct platform_device { struct device dev; } host;
static bool is_port(const struct device *dev)
{
#ifdef HOST_RETAIN_LINK
    return dev == &host.dev;
#else
    return dev == &port;
#endif
}
#define to_platform_device(dev) (&host)
struct shiba_wlan_clocks { u32 dummy; };
""" + elbi + r"""
struct regmap { u32 value; } pmu;
struct gpio_desc { int taken; } rst, en;
struct resource { unsigned start, len; } soc = {0x13130000, 0x5000}, dbg = {0x13150000, 0xd000};
#define resource_size(r) ((r)->len)
static unsigned char window[8], status[0x104];
static struct resource phy = {0x13160000, 0x3000};
static unsigned char pma[0x1ca8], pcs[0x194];
static bool pma_trial, cal_trial;
static bool dbi_trial, eq_trial, port_trial;
static struct resource dbi_res = {0x13400000, 0x381000};
static u32 dbi_word[(0xb48 - 0x34) / 4], eq_word[2];
static const unsigned port_order[] = {0x34, 0x40, 0x70, 0x44, 0x7c, 0x98, 0xa0, 0x8bc, 0xb40, 0xb44, 0x34};
static u32 port_values[22];
static bool port_cal_trial, timing_trial, timing_active;
static bool bridge_trial, train_mapping, id_mapping;
static struct resource cfg_res = {0x60ffe000, 0x2000};
#if defined(HOST_EXTCAPS) || defined(HOST_PCI_EXT)
static u32 cfg_word[PCI_CFG_SPACE_EXP_SIZE / 4];
#elif defined(HOST_EXTCFG) || (defined(HOST_PCI_READ) && !defined(HOST_PME))
static u32 cfg_word[PCI_CFG_SPACE_SIZE / 4 + 1];
#else
static u32 cfg_word[PCI_CFG_SPACE_SIZE / 4];
#endif
static unsigned cfg_resource_fault;
#ifdef HOST_CHIPID
#ifdef HOST_OOBR_CORES
static u32 chip_token[0x648 / 4];
#elif defined(HOST_EROM2_CORES)
static u32 chip_token[0x43c / 4];
#elif defined(HOST_EROM2)
static u32 chip_token[0x27c / 4];
#elif defined(HOST_EROM1)
static u32 chip_token[70];
#elif defined(HOST_EROM)
static u32 chip_token[64];
#else
static u32 chip_token[1];
#endif
static bool chip_claimed, chip_mapped;
#endif
static u32 bridge_page[0xb48 / 4], outbound_page[0x41c / 4];
static enum { B_OK, B_IO, B_DRIFT, B_TYPE } bridge_fault;
static unsigned bridge_reads;
static enum { T_OK, T_IO, T_GPIO, T_PMU, T_DROP, T_PARTIAL, T_STUCK, T_FOREIGN,
              T_OVERRIDE, T_IDLE, T_CAL } timing_fault;
static unsigned timing_reads, timing_pins, timing_pmu, timing_waits, timing_writes;
static bool timing_hit, training_checked;
static u32 aux_live, l1_live;
static unsigned early_lane_fault;
/* Each set has two capability pointer reads enclosing the same eleven words. */
static const unsigned lane_order[] = {
    0x34, 0x40, 0x70, 0x44, 0x7c, 0x98, 0xa0, 0x8bc, 0xb40, 0xb44, 0x710, 0x80c, 0x34
};
static const u32 lane_values[] = {
    0x12340040, 0xc9c35001, 0x420010, 8, 0x736813, 0, 0x10003, 0, 0x4c, 0xd2, 0x10120, 0x1f0, 0x12340040
};
static unsigned eq_reads;
static unsigned dbi_reads, dbi_waits, dbi_checks;
static bool cal_eq_trial, eq_failed;
static unsigned cal_reads, cal_waits, cal_guards, cal_pmu[63], cal_gpio[63];
static enum { EQ_OK, EQ_BASE, EQ_MMIO, EQ_CAP, EQ_CHANGE, EQ_PMU, EQ_RADIO } eq_fault;
static bool gen3_trial, gen3_pending, gen3_active, gen3_injected;
static unsigned gen3_reads, gen3_writes, gen3_guards, gen3_delays;
static u32 gen3_live;
static enum { GEN3_OK, GEN3_DROP, GEN3_BIT0, GEN3_BIT16, GEN3_FOREIGN,
              GEN3_RETRY, GEN3_STUCK, GEN3_REVERT, GEN3_MMIO, GEN3_CAP,
              GEN3_PMU, GEN3_PERST, GEN3_RADIO } gen3_fault;
static struct resource pcs_res = {0x13140000, 0x5000};
static unsigned resets, programmed, down_writes, down_delays, settle, nak, nak_clears, state204;
static unsigned lock_polls[3];
static unsigned settings_reads, settings_delay, settings_drift, settings_check;
static bool gating_trial;
static unsigned gating_reads, gating_waits, gating_pmu[8], gating_gpio[8], enable_checks;
static enum { GATING_OK, GATING_INVALID, GATING_DRIFT, GATING_PMU, GATING_RADIO } gating_fault;
static bool option_trial, l2_trial;
static u32 option_value;
static unsigned option_writes, option_start, option_end, pmu_start, pmu_end;
static enum { NORMAL, DROP_SET, RETRY_REVERT, STUCK_REVERT, FOREIGN_WORD,
              PEER_CHANGED, REVERT_DRIFT, BAD_MMIO, BAD_PMU } option_fault;
static unsigned bad_baseline;
static bool hold_trial, seq_trial, hold_injected;
static char hold_order[12];
static unsigned hold_open, hold_closed;
static unsigned hold_reads, hold_writes, hold_seen[8][4], hold_retries;
static unsigned hold_pmu[96], hold_pins[96];
static u32 hold_l2, hold_exit;
static enum { HOLD_OK, HOLD_DROP, HOLD_FOREIGN, HOLD_RETRY, HOLD_STUCK,
              HOLD_PARTIAL, HOLD_MMIO, HOLD_PMU, HOLD_BIT10, HOLD_PIN } hold_fault;
static const char settings_log[] =
    "PMA settings c710=00112233/11223344/22334455 1078=00000000/00000001/00000002 pairs=3\n";
#define ARRAY_SIZE(x) (sizeof(x) / sizeof(*(x)))
static unsigned state_words;
static bool input_trial;
static unsigned input_reads;
static bool uses_phy, cycle_trial, level_trial, joint_trial;
static char order[24];
static bool gate_trial, source_trial, reset_trial;
static struct resource ctrl = {0x13120000, 0x2000};
static unsigned char apb[0x140c];
static unsigned pulse, dwell, ctrl_reads;
static u32 soft;
static unsigned input_writes;
static u32 input, source;
static unsigned steps;
static bool access_lost;
static unsigned down_samples, post_down_reads, post_down_delay;
static unsigned post_step, post_fail, post_gap, restore_writes;
static bool post_invalid, drop_restore;
enum cleanup_fault { CLEAN, ISOLATION_WRITE, ISOLATION_RETRY, ISOLATION_DRIFT,
                     RESET_CHANGED, ENABLE_CHANGED, RELEASE_FAILED, ISOLATION_STUCK };
static enum cleanup_fault cleanup;
static unsigned pmu_checks;
static u32 level;
static unsigned inject, accesses, level_samples[4];
enum fault {
    OK, CLOCK, RESET, NO_PMU, SOC_RANGE, DBG_RANGE, CLAIM_SOC, CLAIM_DBG, MAP_SOC, MAP_DBG,
    BUSY, BASE_ERR, PIN_CHANGED, SET_ERR, SET_AFTER, NO_LATCH, WRONG_BITS, VERIFY_ERR,
    ALL_ONES, CHANGE, CLEAR_AFTER, CLEAR_ONCE, CLEAR_STUCK, FINAL_ERR, READBACK_ERR,
    LATE_PIN, OTHER_BASE, STALE_STATUS, SECOND_CHANGE,
    BIT10_ON_BYPASS, BIT10_ISOLATED, BIT10_ACTIVE,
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
    RESET_RADIO, RESET_DROP, RESET_STUCK, RESET_DRIFT, RESET_LOCK,
    OTHER_EP, DEEMPH, DEEMPH_VALUE, NO_PCS, PCS_RANGE, PCS_SIZE, CLAIM_PCS, MAP_PCS,
    PMA_BUSY, PLL_TIMEOUT, CDR_TIMEOUT, OC_TIMEOUT, CAL_RADIO, DROP_NAK, DROP_CLEAR_NAK,
    DOWN_BAD, STALE_LOCK, LATE_PLL_LOSS, RETRY_NAK, DOWN_GATE, SETTINGS_DRIFT,
    DOWN_PMU, DOWN_IO, DOWN_OTHER, DOWN_FIRST_IO, DOWN_SECOND_IO,
    DOWN_CHANGE, DOWN_RESET_HIGH, DOWN_RADIO_HIGH, DOWN_INVALID, DOWN_ALREADY_OFF,
    DOWN_CTRL_DRIFT, DOWN_NO_CLEAR, DOWN_BAD_READBACK, DOWN_READBACK_DRIFT, DOWN_END,
    NO_DBI, DBI_BASE, DBI_SIZE, CLAIM_DBI, MAP_DBI, MAP_EQ, DBI_PMU, DBI_RESET, DBI_RADIO, DBI_CLOCK
};
static enum fault fault;
static enum fault cal_fault;
static bool down_fault(void) { return fault >= DOWN_PMU && fault < DOWN_END; }
static bool blocked_cleanup(void) { return cal_fault == RETRY_NAK || cal_fault == CAL_RADIO; }
static bool down_gate_read(void)
{
    return !blocked_cleanup() && (fault == DOWN_PMU || (fault >= DOWN_INVALID && fault < DOWN_END));
}
static bool down_gate_clear(void)
{
    return down_gate_read() && (fault == DOWN_PMU || fault >= DOWN_NO_CLEAR);
}
static unsigned claims, mapped, low, waited, sets, clears, reads, samples, reports, errors;
static unsigned writes, polls, delays;
static u32 gate;
/* Each sample must stop at the first mismatch, before any later access. */
enum post_op { POST_PMU, POST_RESET, POST_ENABLE, POST_GATE, POST_STATUS,
               POST_LEVEL, POST_SOURCE, POST_COUNT };
static bool post_pending(void)
{
    return fault == DOWN_PMU && post_down_delay && !clears &&
           post_step < (post_fail ? post_fail : 4 * POST_COUNT);
}
static bool post_check(enum post_op op)
{
    assert(post_pending() && post_step % POST_COUNT == op);
    assert(post_gap == (post_step / POST_COUNT + 1) / 2 && gate == 0x10140);
    assert(restore_writes == (post_step >= 2 * POST_COUNT));
    post_step++;
    return post_step == post_fail;
}
#ifdef HOST_RELEASE
static bool reset_high, bad_delay;
#ifdef HOST_MODE
static u32 idle_mode;
#endif
static unsigned delay_checks;
#endif
static bool shiba_cell(struct device_node *node, const char *name, unsigned value)
{
#ifdef HOST_RELEASE
    if (!strcmp(name, "perst-delay-us")) {
        assert(cal_trial && node == port.of_node && value == 15000 && !delay_checks++);
        return !bad_delay;
    }
#endif
    assert(cal_trial && node == port.of_node && !strcmp(name, "ep-device-type") && value == 1);
    return fault != OTHER_EP;
}
static bool of_property_present(struct device_node *node, const char *name)
{
    assert(cal_trial && node == port.of_node);
    if (!strcmp(name, "customized-de-emphasis")) return fault == DEEMPH;
    assert(!strcmp(name, "de-emphasis-value"));
    return fault == DEEMPH_VALUE;
}
static int shiba_wlan_gpio_layout(struct device_node *node) { return node == port.of_node; }
static struct gpio_desc *gpiod_get(struct device *dev, const char *name, int flags)
{
    assert(is_port(dev) && flags == GPIOD_ASIS);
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
/* The powered test enters with all three lines already claimed. */
static struct gpio_desc clkreq;
static bool powered;
static unsigned pin_step, pin_fail;
static bool bad_pin(void)
{
    assert(powered && low && en.taken && rst.taken && clkreq.taken);
    pin_step++;
    if (seq_trial && hold_fault == HOLD_PIN &&
        pin_step + (inject - 1) % 4 == hold_pins[(inject - 1) / 4]) {
        hold_injected = true;
        return true;
    }
    return pin_step == pin_fail;
}
static struct gpio_desc *shiba_clkreq_claim(struct device *p, struct gpio_desc *r, struct gpio_desc *e)
{
    assert(!p && !r && !e);
    return NULL;
}
static int shiba_clkreq_check(struct gpio_desc *d, bool active)
{
    assert(d == &clkreq && active);
    return bad_pin() ? -EBUSY : 0;
}
static int shiba_clkreq_switch(struct gpio_desc *d, bool active) { assert(!d && !active); return -EIO; }
static void gpiochip_free_own_desc(struct gpio_desc *d) { assert(!d); }
static int gpiod_get_direction(struct gpio_desc *d)
{
#ifdef HOST_RELEASE
    if (d == &rst)
        return bad_pin() ? GPIO_LINE_DIRECTION_IN : GPIO_LINE_DIRECTION_OUT;
#endif
    assert(d == &en);
    if (post_pending() && post_check(POST_ENABLE))
        return post_invalid ? -EIO : GPIO_LINE_DIRECTION_IN;
    return bad_pin() ? GPIO_LINE_DIRECTION_IN : GPIO_LINE_DIRECTION_OUT;
}
static int gpiod_get_raw_value_cansleep(struct gpio_desc *d)
{
#ifdef HOST_RELEASE
    if (d == &rst)
        return bad_pin() ? -EIO : reset_high;
#endif
    assert(d == &en);
    return !bad_pin();
}
static int gpiod_direction_input(struct gpio_desc *d)
{
    assert(d == &rst && low && !mapped && !claims);
    if (fault == BIT10_ACTIVE) assert(pmu.value == 0x4c1 && !sets && !clears);
    else if (fault != BUSY && fault != CLEAR_STUCK) assert(!(pmu.value & 1));
    low = 0;
    return cleanup == RELEASE_FAILED ? -EIO : 0;
}
static int shiba_wlan_low(struct gpio_desc *d, int dir)
{
#ifdef HOST_RELEASE
    if (d == &rst && reset_high)
        return -EBUSY;
#endif
    assert(rst.taken && en.taken && dir == (d == &rst && low ? 0 : 1));
    if (timing_active && ++timing_pins == inject && timing_fault == T_GPIO) {
        timing_hit = true;
        return -EBUSY;
    }
    if ((dbi_trial || cal_eq_trial) && sets && !clears && d == &rst) dbi_checks++;
    if (powered) {
        assert(d == &rst && dir == GPIO_LINE_DIRECTION_OUT);
        if (post_pending() && post_check(POST_RESET))
            return post_invalid ? -EIO : -EBUSY;
        return bad_pin() ? -EBUSY : 0;
    }
    if (gen3_trial && cal_reads == 48 && nak && !nak_clears) {
        if (d == &rst) {
            gen3_guards++;
            gen3_active = false;
        }
        if (gen3_guards == inject && ((d == &rst && gen3_fault == GEN3_PERST) ||
                                      (d == &en && gen3_fault == GEN3_RADIO))) {
            gen3_injected = true;
            return -EBUSY;
        }
        gen3_pending = d == &en;
    }
    if ((dbi_trial || cal_eq_trial) && sets && !clears) {
        if (dbi_checks == inject && ((d == &rst && fault == DBI_RESET) ||
                                     (d == &en && fault == DBI_RADIO))) return -EBUSY;
    }
    if (cal_eq_trial && d == &en) {
        enable_checks++;
        if (eq_fault == EQ_RADIO && enable_checks == cal_gpio[inject - 1]) {
            eq_failed = true;
            return -EBUSY;
        }
    }
    if (gating_trial && d == &en) {
        enable_checks++;
        if (gating_fault == GATING_RADIO && enable_checks == gating_gpio[inject - 1])
            return -EBUSY;
    }
    if (clears && low && ((d == &rst && cleanup == RESET_CHANGED) ||
                          (d == &en && cleanup == ENABLE_CHANGED))) return -EBUSY;
    if (post_pending() && post_check(d == &rst ? POST_RESET : POST_ENABLE))
        return post_invalid ? -EIO : -EBUSY;
    if (down_samples == 2 && !clears &&
        ((d == &rst && fault == DOWN_RESET_HIGH) || (d == &en && fault == DOWN_RADIO_HIGH)))
        return -EBUSY;
    if (fault == CAL_RADIO && d == &en && resets == 9 && !down_writes) return -EBUSY;
    if (cal_fault == CAL_RADIO && d == &en && resets == 9 && !down_writes) return -ETIMEDOUT;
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
    assert(setup == (reset_trial || dbi_trial || powered) && low && waited == 1 && is_port(dev) && clocks);
    *elbi = (struct shiba_wlan_elbi){.soft_reset = fault == RESET ? 13 : 15, .device_type = 4};
#ifdef HOST_MODE
    elbi->exit_mode = idle_mode;
#endif
    if (fault == BASE_TYPE) elbi->device_type = 3;
    if (fault == BASE_NAK) elbi->slv_pend_sel_nak = 1;
    return fault == CLOCK ? -EAGAIN : 0;
}
static struct regmap *exynos_get_pmu_regmap_by_phandle(struct device_node *np, const char *prop)
{
    assert(np == port.of_node && !strcmp(prop, "samsung,syscon-phandle"));
    return fault == NO_PMU ? NULL : &pmu;
}
static struct resource *platform_get_resource_byname(struct platform_device *p, int type,
                                                      const char *name)
{
    assert(p == &host && type == IORESOURCE_MEM);
    if (!strcmp(name, "config")) {
        assert(id_mapping);
        return cfg_resource_fault == 1 ? NULL : &cfg_res;
    }
    if (!strcmp(name, "dbi")) {
        assert(dbi_trial || cal_eq_trial);
        return fault == NO_DBI ? NULL : &dbi_res;
    }
    if (!strcmp(name, "pcs")) {
        assert(cal_trial);
        return fault == NO_PCS ? NULL : &pcs_res;
    }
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
#ifdef HOST_CHIPID
    if (base == 0x60400000) {
        assert(claims == 7 && len == 0x10000 && !chip_claimed);
        if (cfg_resource_fault == 6) return 0;
        chip_claimed = true;
        return 1;
    }
#endif
    if (!claims) {
        assert(base == 0x13130000 && len == 0x5000);
        if (fault == CLAIM_SOC) return 0;
    } else if (claims == 1) {
        assert(claims == 1 && base == 0x13150000 && len == 0xd000);
        if (fault == CLAIM_DBG) return 0;
    } else if (dbi_trial || (cal_eq_trial && claims == 5)) {
        assert(claims == (cal_eq_trial ? 5U : 2U) && base == 0x13400000 && len == 0x381000);
        if (fault == CLAIM_DBI) return 0;
    } else if (claims == 6) {
        assert(id_mapping && base == 0x60ffe000 && len == 0x2000);
        if (cfg_resource_fault == 2) return 0;
    } else if (claims == 4) {
        assert(cal_trial && base == 0x13140000 && len == 0x5000);
        if (fault == CLAIM_PCS) return 0;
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
#ifdef HOST_CHIPID
    assert(!chip_mapped);
    if (base == 0x60400000) {
        assert(claims == 7 && len == 0x10000 && chip_claimed);
        chip_claimed = false;
        return;
    }
    assert(!chip_claimed);
#endif
    struct resource *r = claims == 7 ? &cfg_res : claims == 6 ? &dbi_res : claims == 5 ? &pcs_res : claims == 4 ? &ctrl :
                         claims == 3 ? (dbi_trial ? &dbi_res : &phy) : claims == 2 ? &dbg : &soc;
    assert(base == r->start && len == r->len);
    claims--;
}
static unsigned regions(void)
{
    return 2U + uses_phy + reset_trial + cal_trial + dbi_trial + cal_eq_trial + id_mapping;
}
static unsigned windows(void)
{
    return regions() + eq_trial + (cal_eq_trial && !port_cal_trial) + bridge_trial;
}
static void *ioremap(unsigned base, unsigned len)
{
    assert(low && claims == regions() && !sets);
#ifdef HOST_CHIPID
    if (base == 0x60400000) {
        assert(mapped == 8 && len == sizeof(chip_token) && chip_claimed && !chip_mapped);
        if (cfg_resource_fault == 7) return NULL;
        chip_mapped = true;
        return chip_token;
    }
#endif
    if (!mapped) {
        assert(base == 0x13134000 && len == 8);
        if (fault == MAP_SOC) return NULL;
        mapped++;
        return window;
    }
    if (mapped == 4) {
        assert(cal_trial && base == 0x13140000 && len == sizeof(pcs));
        if (fault == MAP_PCS) return NULL;
        mapped++;
        return pcs;
    }
    if ((bridge_trial || train_mapping) && mapped == 5) {
        assert(base == 0x13400000 && len == sizeof(bridge_page));
        if (fault == MAP_DBI) return NULL;
        mapped++;
        return bridge_page;
    }
    if ((bridge_trial || train_mapping) && mapped == 6) {
        assert(base == 0x13700000);
#if defined(HOST_WINDOWS) || defined(HOST_LAYOUT)
        assert(len == sizeof(outbound_page));
#else
        assert(len == 0x408);
#endif
        if (fault == MAP_EQ) return NULL;
        mapped++;
        return outbound_page;
    }
    if ((eq_trial && mapped == 3) || (cal_eq_trial && mapped == 6)) {
        assert(base == 0x13400890 && len == 4);
        if (fault == MAP_EQ) return NULL;
        mapped++;
        return eq_word;
    }
    if (mapped == 3) {
        assert(reset_trial && base == 0x13120000 && len == (cal_trial ? sizeof(apb) : 0x3dc));
        if (fault == MAP_CTRL) return NULL;
        mapped++;
        return apb;
    }
    if ((dbi_trial && mapped == 2) || (cal_eq_trial && mapped == 5)) {
        assert(base == 0x13400034 && len == (port_trial || port_cal_trial ? sizeof(dbi_word) : 4));
        if (fault == MAP_DBI) return NULL;
        mapped++;
        return dbi_word;
    }
    if (mapped == 2) {
        assert(uses_phy && base == 0x13160000 && len == (cal_trial ? sizeof(pma) : pma_trial ? 0x1860 : 0xa84));
        if (fault == MAP_PHY) return NULL;
        mapped++;
        return pma;
    }
    bool extended = gating_trial;
#ifdef HOST_BIT10
    extended = true;
#endif
    assert(mapped == 1 && base == 0x1315c700 && len == (extended ? 0x104 : 0x38));
    if (fault == MAP_DBG) return NULL;
    mapped++;
    return status;
}
static void *pci_remap_cfgspace(unsigned base, unsigned len)
{
    assert(id_mapping && base == 0x60ffe000 && claims == 7 && mapped == 7 && !sets);
#if defined(HOST_EXTCAPS) || defined(HOST_PCI_EXT)
    assert(len == 4096);
#elif defined(HOST_EXTCFG) || (defined(HOST_PCI_READ) && !defined(HOST_PME))
    assert(len == 0x104);
#elif defined(HOST_CAPS)
    assert(len == 256);
#elif defined(HOST_INVENTORY)
    assert(len == 0x38);
#elif defined(HOST_HEADER)
    assert(len == 16);
#else
    assert(len == 4);
#endif
    if (cfg_resource_fault == 3) return NULL;
    mapped++;
    return cfg_word;
}
static void iounmap(void *ptr)
{
#ifdef HOST_CHIPID
    if (ptr == chip_token) {
        assert(mapped == 8 && chip_mapped && chip_claimed);
        chip_mapped = false;
        return;
    }
    assert(!chip_mapped);
#endif
    void *stack[] = {window, status, pma, apb, pcs, dbi_word, eq_word, cfg_word};
    if (bridge_trial || train_mapping) {
        stack[5] = bridge_page;
        stack[6] = outbound_page;
    }
    if (dbi_trial) {
        stack[2] = dbi_word;
        stack[3] = eq_word;
    }
    assert(low && mapped && mapped <= windows() && ptr == stack[mapped - 1]);
    mapped--;
}
static int regmap_update_bits(struct regmap *m, unsigned reg, unsigned mask, unsigned v)
{
    assert(m == &pmu && reg == 0x3ec8 && mask == 1 && v <= 1);
    assert(low && claims == regions() && mapped == windows() && en.taken && rst.taken);
    if (v) {
        assert(!sets && !clears && reads == 1 && m->value == 0xc0);
        sets++;
        if (fault == SET_ERR) return -EIO;
        if (fault != NO_LATCH) m->value = fault == STALE_STATUS ? 0xc1 : 1;
        if (fault == BIT10_ON_BYPASS) m->value = 0x4c1;
        if (fault == WRONG_BITS) m->value |= 0x800;
        return fault == SET_AFTER ? -EIO : 0;
    }
    assert(sets && clears < 2);
#ifdef HOST_BIT10
    if (bit10_blocked) {
        /* An uncertain PMU request stops before Gen3. A failed PERST
         * assertion stops with Gen3 set. Both must skip clock access. */
        assert(!settle && !down_writes && gate == 0x10141 && source == 7 && input == 4);
        assert(!clears && hold_l2 == 0xf00 && hold_exit == 1);
        assert(hold_writes == (gen3_live == 0x12000 ? 3U : 2U));
    } else
#endif
    if (joint_trial) {
        if (down_fault()) {
            assert(access_lost && source == 7 && input == 4);
            assert(level == (restore_writes && !drop_restore ? 0U : 0x14U));
            assert(gate == (down_gate_clear() && fault != DOWN_NO_CLEAR ? 0x10140U : 0x10141U));
        } else if (fault == DOWN_GATE) {
            assert(gate == 0x10141 && level == 0x14 && source == 7 && !input);
        } else if (fault == OSC_REOPEN || fault == RETRY_REOPEN) {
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
    if (fault == CLEAR_STUCK || cleanup == ISOLATION_STUCK) return -EIO;
    if ((fault == CLEAR_ONCE || cleanup == ISOLATION_RETRY) && clears == 1) return -EIO;
    m->value = (m->value & ~mask) | 0xc0;
    return fault == CLEAR_AFTER || cleanup == ISOLATION_WRITE ? -EIO : 0;
}
static int regmap_read(struct regmap *m, unsigned reg, unsigned *v)
{
    assert(m == &pmu && reg == 0x3ec8 && mapped == windows() && low);
    reads++;
    gen3_active = gen3_pending;
    gen3_pending = false;
    if (gen3_active && gen3_fault == GEN3_PMU && gen3_guards == inject) {
        gen3_active = false;
        gen3_injected = true;
        *v = 0x401;
        return 0;
    }
    if ((fault == BASE_ERR && reads == 1) || (fault == VERIFY_ERR && reads == 2)
        || (fault == FINAL_ERR && reads == 5) || (fault == READBACK_ERR && reads >= 5))
        return -EIO;
    if (fault == SECOND_CHANGE && reads == 3) m->value |= 0x40;
    *v = m->value;
    if (timing_active && ++timing_pmu == inject && timing_fault == T_PMU) {
        timing_hit = true;
        *v |= 0x400;
    }
    if (dbi_trial && fault == DBI_PMU && reads == inject) *v |= 0x400;
    if (clears && cleanup == ISOLATION_DRIFT) *v |= 0x400;
    if (down_fault() && settle && !clears) {
        access_lost = true;
        down_samples++;
        if (fault == DOWN_IO || (fault == DOWN_FIRST_IO && down_samples == 1) ||
            (fault == DOWN_SECOND_IO && down_samples == 2)) return -EIO;
        *v = fault == DOWN_OTHER || (fault == DOWN_CHANGE && down_samples == 1) ? 0x4c1 : 0xc1;
        if (post_pending() && post_check(POST_PMU)) {
            if (post_invalid) return -EIO;
            *v = 0x401;
        }
    }
    if (gate_trial && fault == INPUT_LOST && input_writes && !clears) {
        access_lost = true;
        return -EIO;
    }
    if (joint_trial && steps && (gate_trial ? level != 0 : state_words < 8) && !clears) {
        pmu_checks++;
        if (hold_trial && (hold_fault == HOLD_PMU || hold_fault == HOLD_BIT10) &&
            pmu_checks == hold_pmu[inject - 1]) {
            hold_injected = true;
            if (hold_fault == HOLD_PMU) return -EIO;
            *v |= 0x400;
        }
        if (cal_eq_trial && eq_fault == EQ_PMU && pmu_checks == cal_pmu[inject - 1]) {
            eq_failed = true;
            *v |= 0x400;
        }
        if (gating_trial && gating_fault == GATING_PMU && pmu_checks == gating_pmu[inject - 1])
            *v |= 0x400;
        if (option_trial && option_fault == BAD_PMU && pmu_checks == inject) return -EIO;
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
    if (timing_active) {
        assert(min == 10 && max == 20);
        timing_waits++;
        return;
    }
    if (post_pending()) {
        assert(post_step == (post_gap * 2 + 1) * POST_COUNT && min == 10 && max == 20);
        post_gap++;
        return;
    }
    if (min == 1000) {
        assert(max == 1500 && pma_trial && settle == 1 && gate == 0x10141);
        return;
    }
    if (min == 50) {
        assert(max == 100 && pma_trial && down_writes && down_delays == 2);
        settle++;
        if (fault == DOWN_GATE) input = 0;
        return;
    }
    assert(min == 10 && max == 20);
    if (gating_trial && gating_reads % 2) gating_waits++;
    if (cal_eq_trial && !eq_failed &&
        (port_cal_trial ? cal_reads == (bridge_trial ? 36U : 19U) : cal_reads % 24 == 9)) cal_waits++;
    if (gen3_active) {
        if (!gen3_injected) assert(gen3_reads % 24 == 9);
        gen3_delays++;
    }
    if (cal_trial && settings_reads % 4 == 2 && input == 7 && source == 0x33)
        settings_delay++;
    assert(joint_trial || level_trial || (cycle_trial && (state_words & 1)));
    assert(low && pmu.value == 1 && !clears);
}
static void udelay(int us)
{
    assert(low && sets && !clears);
    if (dbi_trial || (cal_eq_trial && samples < 12)) assert(us == 10 && ++dbi_waits <= 2);
    if (access_lost && down_fault()) {
        assert(down_gate_clear() && us == 10 && post_down_reads == 2 && !post_down_delay);
        post_down_delay++;
        return;
    }
    if (us == 1) {
        assert(pma_trial && (down_writes == 6 || down_writes == 7));
        assert(down_delays++ == down_writes - 6);
    } else if (cal_trial && resets == 7) {
        assert(us == 10 && dwell == 2);
        dwell++;
    } else if (us == 100) {
        assert(writes == 1 && !polls && !delays);
        delays++;
    } else {
        assert(us == 10);
        if (pulse && source == 0x33) assert(++dwell == pulse - 1);
    }
}
static void gen3_state(void)
{
    assert(gen3_trial && gen3_active && !access_lost && !down_writes && !settle);
    assert(mapped == 7 && low && en.taken && rst.taken && pmu.value == 1 && !clears);
    assert(cal_reads == 48 && cal_guards == 18 && settings_reads == 12 && !bad_baseline);
    assert(resets == 9 && programmed == 83 && nak && input == 4 && source == 7);
    assert(soft == 15 && level == 0x15 && gate == 0x10141 && pmu_checks > settings_check);
    settings_check = pmu_checks;
}
static void hold_state(void)
{
    assert(!access_lost && !down_writes && !settle && nak && !nak_clears);
    assert(low && rst.taken && en.taken && pmu.value == 1 && !clears && mapped == windows());
    assert(settings_reads == 12 && resets == 9 && programmed == 83 && pulse == 3);
    assert(soft == 15 && level == 0x15 && gate == 0x10141);
    assert((input == 7 && source == 0x33) || (input == 4 && source == 7) ||
           (fault == STUCK_INPUT && input == 7 && source == 7));
}
static u32 hold_read(void *p)
{
    unsigned index = p == status + 0x10 ? 0 : p == apb + 0x1078 ? 1 : p == eq_word ? 2 : 3;
    hold_state();
    assert(index < 2 || seq_trial);
    assert(pmu_checks > settings_check && hold_reads < ARRAY_SIZE(hold_pmu));
    settings_check = pmu_checks;
    if (hold_fault == HOLD_OK && !bad_baseline) {
        hold_pmu[hold_reads] = pmu_checks;
        if (powered) {
            /* A failed pin check ends that group. Cleanup needs a fresh group. */
            unsigned good_pins = pin_step - (pin_fail <= pin_step ? pin_fail : 0);
            assert(!(good_pins % 4) && good_pins >= 4);
            if (hold_reads) assert(pin_step >= hold_pins[hold_reads - 1] + 4);
            hold_pins[hold_reads] = pin_step;
        }
        assert(hold_writes < ARRAY_SIZE(hold_seen));
        hold_seen[hold_writes][index]++;
        if (hold_writes == 1 && index == 1) {
            if (input == 7) hold_open++;
            else hold_closed++;
        }
    }
    if (++hold_reads == inject && hold_fault == HOLD_MMIO) {
        hold_injected = true;
        return ~0U;
    }
    return (u32[]){hold_l2, hold_exit, gen3_live, 0x12340040}[index];
}
static void hold_write(void *p, u32 value)
{
    unsigned index = p == status + 0x10 ? 0 : p == apb + 0x1078 ? 1 : 2;
    u32 *live = (u32 *[]){&hold_l2, &hold_exit, &gen3_live}[index];
    u32 before = (u32[]){0xc00, 0, 0x2001}[index], target = (u32[]){0xf00, 1, 0x12000}[index];
    bool apply = value == target;
    hold_state();
    assert(!bad_baseline && (seq_trial || !index));
    bool stuck = fault == STUCK_SOURCE || fault == STUCK_INPUT;
    assert(input == (!index && (apply || stuck) ? 7U : 4U));
    assert(index == 2 ? pmu_checks > settings_check : pmu_checks == settings_check);
    settings_check = pmu_checks;
    assert(hold_writes + 1 < sizeof(hold_order));
    hold_order[hold_writes++] = (apply ? "LXG" : "lxg")[index];
    if (apply) {
        assert(*live == before && !hold_injected);
        assert(hold_l2 == (index ? 0xf00U : 0xc00U) && hold_exit == (index == 2));
        if (inject == index + 1 && (hold_fault == HOLD_DROP || hold_fault == HOLD_FOREIGN)) {
            hold_injected = true;
            if (hold_fault == HOLD_DROP) return;
            value ^= 0x80;
        }
        if (hold_fault == HOLD_PARTIAL && !index) {
            hold_injected = true;
            value = inject == 1 ? 0xd00 : 0xe00;
        }
    } else {
        assert(value == before && (*live == target || (!index && hold_fault == HOLD_PARTIAL)));
        if (inject == index + 1 && (hold_fault == HOLD_STUCK || hold_fault == HOLD_RETRY)) {
            hold_injected = true;
            assert(++hold_retries <= 2);
            if (hold_fault == HOLD_STUCK || hold_retries == 1) return;
        }
    }
    *live = value;
}
static void timing_state(void)
{
    assert(timing_trial && !powered && low && pmu.value == 1 && !down_writes);
    assert(cal_reads == 44 && programmed == 83 && pulse == 3 && soft == 15);
    assert(gate == 0x10141 && level == 0x15 && input == 4 && source == 7 && nak == 1);
}

static void timing_write(void *address, u32 value)
{
    timing_state();
    bool l1 = address == dbi_word + (0xb44 - 0x34) / 4;
    assert(l1 || address == dbi_word + (0xb40 - 0x34) / 4);
    assert(training_checked && ++timing_writes <= 5);
    training_checked = false;
    u32 *live = l1 ? &l1_live : &aux_live;
    assert(l1 ? aux_live == 0x1a : l1_live == 0xd2);
    assert(value != *live && (value == (l1 ? 0xeaU : 0x1aU) || value == (l1 ? 0xd2U : 0x4cU)));
    if (value == 0x1a || value == 0xea) assert(timing_writes == (l1 ? 2U : 1U));
    if (timing_fault == T_STUCK && timing_writes >= inject) {
        timing_hit = true;
        return;
    }
    if (timing_writes == inject) {
        if (timing_fault == T_DROP) {
            timing_hit = true;
            return;
        }
        if (timing_fault == T_PARTIAL) {
            timing_hit = true;
            value ^= l1 ? 8 : 2;
        }
        if (timing_fault == T_FOREIGN) {
            timing_hit = true;
            value |= 0x100;
        }
    }
    *live = value;
}

static u32 timing_read(void *p)
{
    timing_state();
    assert(!training_checked);
    if (++timing_reads == inject && timing_fault == T_IO) {
        timing_hit = true;
        return ~0U;
    }
    if (p == apb + 0x54) {
        training_checked = true;
        return 0;
    }
    void *addresses[] = {status, status + 0x34, window, window + 4, pma + 0x32c, apb + 0x3d8};
    u32 values[] = {gate, 0xa0d, level, source, input, nak};
    for (unsigned i = 0; i < ARRAY_SIZE(addresses); i++)
        if (p == addresses[i]) return values[i];
    for (unsigned i = 0; i < ARRAY_SIZE(lane_order); i++) {
        if (p != dbi_word + (lane_order[i] - 0x34) / 4) continue;
        if (i == 7 && timing_fault == T_OVERRIDE && timing_writes == inject) {
            timing_hit = true;
            return 1;
        }
        return i == 8 ? aux_live : i == 9 ? l1_live : lane_values[i];
    }
    assert(0);
}

static void writel(u32 value, void *address)
{
    if (timing_active) return timing_write(address, value);
    assert(!dbi_trial && address != dbi_word);
    if (hold_trial && (address == eq_word || address == status + 0x10 || address == apb + 0x1078)) {
        hold_write(address, value);
        return;
    }
    if (address == eq_word) {
        gen3_state();
        assert(++gen3_writes <= 3);
        if (gen3_writes == 1) {
            assert(gen3_live == 0x2001 && value == 0x12000 && !gen3_reads && gen3_guards == 1);
            if (gen3_fault == GEN3_DROP) return;
            if (gen3_fault == GEN3_BIT0) value = 0x2000;
            if (gen3_fault == GEN3_BIT16) value = 0x12001;
            if (gen3_fault == GEN3_FOREIGN) value |= 0x80;
        } else {
            assert(value == 0x2001 && gen3_live != value && !(gen3_live & ~0x12001U));
            if (!gen3_injected) assert(gen3_reads == (gen3_writes == 2 ? 48U : 96U));
            if (gen3_fault == GEN3_STUCK || (gen3_fault == GEN3_RETRY && gen3_writes == 2))
                return;
        }
        gen3_live = value;
        return;
    }
    assert(address != status + 0x100);
    if (address == status + 0x10 || address == apb + 0x1078) {
        assert(joint_trial && option_trial && address == (l2_trial ? status + 0x10 : apb + 0x1078));
        assert(mapped == 5 && low && en.taken && rst.taken && pmu.value == 1 && !clears);
        assert(!access_lost && !settle && !down_writes && resets == 9 && programmed == 83 && nak == 1);
        assert(lock_polls[0] == 3 && lock_polls[1] == 2 && lock_polls[2] == 2);
        assert(gate == 0x10141 && level == 0x15 && source == (l2_trial ? 0x33U : 7U));
        assert(input == (l2_trial ? 7U : 4U) && settings_check == pmu_checks);
        assert(++option_writes <= 3);
        if (option_writes == 1) {
            assert(settings_reads == 17 && value == (l2_trial ? 0xf00U : 1U));
            if (option_fault == DROP_SET) return;
            if (option_fault == FOREIGN_WORD) value ^= 2;
        } else {
            assert(value == (l2_trial ? 0xc00U : 0U) && option_value == (l2_trial ? 0xf00U : 1U));
            if (option_fault == STUCK_REVERT || (option_fault == RETRY_REVERT && option_writes == 2))
                return;
        }
        option_value = value;
        return;
    }
    if (joint_trial) {
        assert(mapped == windows() && low && en.taken && rst.taken && pmu.value == 1 && !clears);
        assert(steps < sizeof(order) - 1);
        if (access_lost && down_fault()) {
            if (address == window) {
                assert(post_pending() && post_step == 2 * POST_COUNT && !restore_writes);
                assert(level == 0x14 && value == 0 && source == 7 && gate == 0x10140);
                assert(post_gap == 1 && post_down_delay && down_samples == 4);
                restore_writes++;
                if (!drop_restore) level = value;
                return;
            }
            assert(down_gate_clear() && address == status && down_samples == 2);
            assert(post_down_reads == 1 && writes == 1 && gate == 0x10141 && value == 0x10140);
            assert(level == 0x14 && source == 7 && input == 4);
            order[steps++] = 'S';
            writes++;
            if (fault != DOWN_NO_CLEAR) gate = value;
            return;
        }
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
        if (pulse) assert(pulse >= 3 && dwell == pulse - 1 + (resets >= 7));
        if (cal_trial && address == apb + 0x3d8) {
            if (value) {
                assert(value == 1 && resets == 6 && !programmed);
                nak = fault != DROP_NAK;
            } else {
                assert(nak && resets == 9 && !settle && !down_writes);
                assert(++nak_clears <= 2);
                if (fault != DROP_CLEAR_NAK && ((fault != RETRY_NAK && cal_fault != RETRY_NAK) ||
                                                 nak_clears == 2))
                    nak = 0;
            }
            return;
        }
        if (cal_trial && resets < 9 && pulse == 3 && input == 7 && source == 0x33 &&
            address != pma + 0x32c && address != window + 4) {
            void *sequence[] = {PROGRAM_OFFSETS};
            assert(!settle && gate == 0x10141 && level == 0x15 && ctrl_reads == 21);
            if (address == apb + 0x1400 || address == apb + 0x1404 || address == apb + 0x1408) {
                assert((address == apb + (unsigned[]){0x1404, 0x1408, 0x1400}[resets % 3]));
                assert(value == (resets / 3 != 1));
                if (resets >= 6) assert(programmed == 83);
                if (resets == 7) assert(dwell == 3);
                resets++;
            } else {
                assert(resets == 6 && programmed < 83);
                if (programmed == 72 && address == pcs + 0x190) {
                    assert(fault == LEVEL_INVALID);
                    programmed++; /* invalid 0x1350 read, skip the write */
                }
                assert(sequence[programmed++] == address);
                if (address == pma + 0x1350) assert(value == 0xa5);
                if (address == pma + 0x204) state204 = value;
            }
            return;
        }
        if (pma_trial && input == 4 && !settle && address != status &&
            address != pma + 0x32c && address != window && address != window + 4) {
            assert(level == 0x14 && source == 7 && (input_writes == 2 || input_writes == 3));
            unsigned offsets[] = {0x204, 0x1044, 0x1048, 0x104c, 0x1050, 0x185c, 0x208, 0x580, 0x928, 0xc};
            u32 values[] = {state204, 0x2a, 0xaa, 0xa8, 0x80, 0xa, 0xff, 0xa, 0xaa, 0xa};
            assert(!settle && down_writes < 10 && gate == 0x10141);
            if (address == pma + 0x1044 && !down_writes) {
                assert(fault == LEVEL_INVALID);
                down_writes++;
            }
            assert(address == pma + offsets[down_writes] && value == values[down_writes]);
            down_writes++;
            return;
        }
        if (address == pma + 0x32c || address == window + 4) {
            assert(gate_trial && writes == 1 && gate == 0x10141 && level == 0x15 && !settle);
            if (address == pma + 0x32c) {
                if (value == 3) {
                    assert(!input_writes && input_reads >= 4 && input == 4 && source == 7);
                    order[steps++] = 'I';
                    if (fault != DROP_OPEN) input = 7;
                } else {
                    assert(!value && input_writes && source == 7);
                    if (hold_trial && !hold_injected && !bad_baseline)
                        assert(hold_l2 == 0xf00 && !hold_exit && gen3_live == 0x2001);
                    order[steps++] = 'C';
                    if (fault != STUCK_INPUT && (fault != DROP_CLOSE || input_writes > 1))
                        input = 4;
                }
                input_writes++;
            } else {
                assert(source_trial && input == (settle ? 4U : 7U));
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
            assert(input == 4 && source == 7);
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
/* A six-register state check before each DBI pass, then one after both. */
static u32 bridge_value(void *p, unsigned index, bool calibrated)
{
    static const unsigned offsets[] = {
        4, 8, 0xc, 0x10, 0x14, 0x18, 0x1c, 0x20, 0x24, 0x28, 0x2c, 0x30, 0x38, 0x3c,
        0x300004, 0x300204, 0x300404
    };
    assert(index < 30 && index == bridge_reads % 30 && calibrated == (bridge_reads >= 60));
    u32 value;
    if (index < 12 || index == 29) {
        unsigned i = index == 29 ? 12 : index;
        assert(p == bridge_page + lane_order[i] / 4);
        value = lane_values[i];
    } else {
        unsigned off = offsets[index - 12];
        if (off >= 0x300000) assert(p == outbound_page + (off - 0x300000) / 4);
        else assert(p == bridge_page + off / 4);
        value = (calibrated ? 0x80000000 : 0x10000000) | off;
        if (off == 0xc) value = calibrated ? 0x00810000 : 0x00010000;
    }
    if (++bridge_reads == inject && bridge_fault != B_OK) {
        eq_failed = true;
        if (bridge_fault == B_IO) return ~0U;
        if (bridge_fault == B_TYPE) return 0;
        return value ^ BIT(31);
    }
    return value;
}
static u32 calibrated_read(void *p)
{
    unsigned phase = port_cal_trial ? 1 : cal_reads / 24;
    unsigned pos = port_cal_trial ? cal_reads : cal_reads % 24;
    unsigned width = bridge_trial ? 36 : port_cal_trial ? 19 : 9, offset = pos % width;
    void *expected[] = {status, status + 0x34, window, window + 4, pma + 0x32c,
                        apb + 0x3d8, dbi_word, eq_word, dbi_word};
    u32 values[] = {gate, 0xa0d, level, source, input, nak, 0x12340040,
                    phase ? 0x81002001 : 0, 0x12340040};
    if (gen3_trial) values[7] = bad_baseline == 7 + phase ? 0x12000 : 0x2001;
    assert(phase < 2 && !access_lost && !settle && !down_writes);
    assert(pulse == 3 && soft == 15 && programmed == 83 && resets == 9 && nak);
    assert(lock_polls[0] == 3 && lock_polls[1] == 2 && lock_polls[2] == 2);
    assert(gate == 0x10141 && level == 0x15 && input == (phase ? 4U : 7U));
    assert(source == (phase ? 7U : 0x33U) && cal_waits == (port_cal_trial ? 0 : phase) + (pos >= width));
    u32 value;
    if (bridge_trial && offset >= 6) {
        value = bridge_value(p, offset - 6, true);
    } else if (port_cal_trial && offset >= 6) {
        unsigned index = offset - 6;
        assert(p == dbi_word + (lane_order[index] - 0x34) / 4);
        /* A stable change between phases is a measurement, not a fault. */
        value = lane_values[index];
        if (!timing_trial) value ^= index == 10 ? 0x20 : index == 11 ? 0x100 : 0;
        if (timing_trial && timing_fault == T_CAL && index == inject) value ^= BIT(30);
    } else {
        assert(p == expected[offset]);
        value = values[offset];
    }
    if (!offset || offset >= 6) {
        assert(pmu_checks > settings_check && cal_guards < ARRAY_SIZE(cal_pmu));
        settings_check = pmu_checks;
        if (eq_fault == EQ_OK) {
            cal_pmu[cal_guards] = pmu_checks;
            cal_gpio[cal_guards] = enable_checks;
        }
        cal_guards++;
    }
    cal_reads++;
    if (eq_fault == EQ_MMIO && cal_reads == inject) {
        eq_failed = true;
        return ~0U;
    }
    if (eq_fault == EQ_CAP && cal_reads == inject) {
        assert(offset == 6 || offset == width - 1);
        eq_failed = true;
        return value ^ 0x100;
    }
    if (port_cal_trial && eq_fault == EQ_CHANGE && cal_reads == inject) {
        assert(pos >= width && offset > 6 && offset < width - 1);
        eq_failed = true;
        return value ^ BIT(31);
    }
    if (eq_fault == EQ_CHANGE && phase + 1 == inject) {
        if (pos == 16) return values[offset] ^ 0x80000000;
        if (pos == 23) eq_failed = true;
    }
    return value;
}
/* Observe the target, recheck before restoring, then verify the original word. */
static u32 gen3_read(void *p)
{
    void *expected[] = {status, status + 0x34, window, window + 4, pma + 0x32c,
                        apb + 0x3d8, dbi_word, eq_word, dbi_word};
    u32 values[] = {gate, 0xa0d, level, source, input, nak, 0x12340040, gen3_live, 0x12340040};
    unsigned pos = gen3_reads % 24, offset = pos % 9;
    assert(gen3_writes && gen3_reads < 144);
    if (!gen3_injected) {
        assert(p == expected[offset] && gen3_delays == gen3_reads / 24 + (pos >= 9));
        if (!offset || offset >= 6) gen3_state();
    }
    gen3_reads++;
    if (gen3_fault == GEN3_MMIO && gen3_reads == inject) {
        gen3_injected = true;
        return ~0U;
    }
    if (p == dbi_word && gen3_fault == GEN3_CAP && gen3_reads == inject) {
        gen3_injected = true;
        return 0x12340140;
    }
    if (gen3_fault == GEN3_REVERT && gen3_reads == 24) gen3_live = 0x2001;
    for (unsigned i = 0; i < ARRAY_SIZE(expected); i++)
        if (p == expected[i]) return values[i];
    assert(0);
    return 0;
}
#ifndef HOST_PCIE_CTL
#define readb(p) ((void)(p), assert(0), 0U)
#define readw(p) ((void)(p), assert(0), 0U)
#endif
static u32 readl(void *p)
{
    if (timing_active) return timing_read(p);
    void *addresses[] = {status, status + 0x34, window, window + 4};
    assert(low && pmu.value == 1 && mapped == windows() && sets == 1 && !clears);
    if (dbi_trial || (cal_eq_trial && samples < 12)) {
        unsigned access = dbi_reads + eq_reads;
        unsigned width = eq_trial || cal_eq_trial ? 3 : 1;
        if (port_trial) width = ARRAY_SIZE(port_order);
        if (port_cal_trial) width = ARRAY_SIZE(lane_order);
        if (bridge_trial) width = 30;
        if ((port_trial || port_cal_trial) && p != status && p != status + 0x34 && p != window && p != window + 4) {
            unsigned phase = access / width;
            const unsigned *order = port_cal_trial ? lane_order : port_order;
            assert(phase < 2);
            assert(dbi_checks == access + 1 && dbi_waits == phase + 1);
            assert(samples == 4 * (phase + 1) && reads == 3 + access + phase);
            if (bridge_trial) return bridge_value(p, dbi_reads++ % width, false);
            assert(p == dbi_word + (order[access % width] - 0x34) / 4);
            if (port_cal_trial) {
                u32 value = lane_values[dbi_reads++ % width];
                if (timing_trial && timing_fault == T_IDLE && (dbi_reads - 1) % width == inject)
                    value ^= BIT(30);
                if (dbi_reads == early_lane_fault) return phase ? value ^ 1 : ~0U;
                return value;
            }
            return port_values[dbi_reads++];
        }
        if (p == dbi_word || p == eq_word) {
            unsigned phase = access / width;
            assert(phase < 2 && (p == eq_word) == (access % width == 1));
            assert(dbi_checks == access + 1 && dbi_waits == phase + 1);
            assert(samples == 4 * (phase + 1) && reads == 3 + access + phase);
            if (p == eq_word) return eq_word[eq_reads++];
            return dbi_word[dbi_reads++];
        }
        assert(samples < 12 && p == addresses[samples % 4] && access == samples / 4 * width);
        assert(reads == 2 + samples / 4 * (width + 1));
        samples++;
        u32 value = p == status ? 0x10140 : p == window + 4 ? 7 : 0;
        return fault == DBI_CLOCK && samples == inject ? value ^ 1 : value;
    }
    if (hold_trial && settings_reads == 12 &&
        (p == dbi_word || p == eq_word || p == status + 0x10 || p == apb + 0x1078))
        return hold_read(p);
    if (port_cal_trial && !bad_baseline && settings_reads == 12 &&
        cal_reads < (bridge_trial ? 78U : 44U) && !eq_failed &&
        input == 4 && (cal_reads || p == status))
        return calibrated_read(p);
    if (!port_cal_trial && !hold_trial && cal_eq_trial && settings_reads == 12 && cal_reads < 48 &&
        !eq_failed && (cal_reads != 24 || (input == 4 && p == status)))
        return calibrated_read(p);
    if (gen3_active) return gen3_read(p);
    assert(p != dbi_word && p != eq_word);
    if (access_lost && down_fault()) {
        if (post_pending()) {
            assert(writes == 2 && down_samples == 3 + post_step / POST_COUNT);
            unsigned i = post_step % POST_COUNT - POST_GATE;
            u32 good[] = { gate, 0, level, source };
            u32 bad[] = { 0x10141, 4, 0x15, 0x33 };
            assert(i < 4 && p == addresses[i]);
            if (post_check(POST_GATE + i) && !drop_restore) return post_invalid ? ~0U : bad[i];
            return good[i];
        }
        assert(down_gate_read() && p == status && down_samples == 2);
        assert(settle && level == 0x14 && source == 7 && input == 4);
        post_down_reads++;
        if (post_down_reads == 1) {
            assert(writes == 1 && gate == 0x10141);
            if (fault == DOWN_INVALID) return ~0U;
            if (fault == DOWN_ALREADY_OFF) return 0x10140;
            if (fault == DOWN_CTRL_DRIFT) return 0x10143;
        } else {
            assert(down_gate_clear() && post_down_reads == 2 && writes == 2);
            if (fault == DOWN_BAD_READBACK) return ~0U;
            if (fault == DOWN_READBACK_DRIFT) return 0x10142;
        }
        return gate;
    }
    if (joint_trial) {
        assert(!access_lost);
        assert(++accesses < (seq_trial ? 480U : 320U));
        if (option_trial && option_fault == BAD_MMIO && accesses == inject) return ~0U;
        if (pulse) assert(pulse >= 3 && dwell == pulse - 1 + (resets >= 7));
        if (p == status + 0x100) {
            unsigned phase = gating_reads / 2;
            assert(gating_trial && phase < 4 && !down_writes && !settle);
            assert(gate == 0x10141 && level == 0x15 && soft == 15);
            assert(input == (phase == 3 ? 4U : 7U) && source == (phase == 3 ? 7U : 0x33U));
            assert(settings_reads == (phase < 3 ? 4 * (phase + 1) : 12));
            assert(gating_waits == (gating_reads + 1) / 2 && pmu_checks > settings_check);
            assert(pulse == (phase ? 3U : 0U) && resets == (phase < 2 ? 0U : 9U));
            assert(nak == (phase >= 2) && programmed == (phase < 2 ? 0U : 83U));
            settings_check = pmu_checks;
            if (gating_fault == GATING_OK) {
                gating_pmu[gating_reads] = pmu_checks;
                gating_gpio[gating_reads] = enable_checks;
            }
            gating_reads++;
            if (gating_reads == inject && gating_fault == GATING_INVALID) return ~0U;
            u32 v = (u32[]){0, 0x421, 0x22, 0x300}[phase];
            return gating_reads == inject && gating_fault == GATING_DRIFT ? v ^ 1 : v;
        }
        if (p == status + 0x10 || p == apb + 0x1078) {
            unsigned phase = settings_reads / 4;
            if (option_trial && phase >= 3) {
                assert(!down_writes && !settle && nak && pmu_checks > settings_check);
                assert(source == (l2_trial ? 0x33U : 7U) && input == (l2_trial ? 7U : 4U));
                assert(level == 0x15 && gate == 0x10141);
                if (settings_reads == 12) {
                    option_start = accesses;
                    pmu_start = pmu_checks;
                }
                settings_check = pmu_checks;
                settings_reads++;
                bool target = p == (l2_trial ? status + 0x10 : apb + 0x1078);
                if (bad_baseline == 7 && settings_reads <= 16 && target) return option_value ^ 1;
                /* Return a stable but incorrect pair after immediate readback succeeds. */
                if (option_fault == REVERT_DRIFT && settings_reads > 23 && target)
                    return option_value ^ 2;
                if (target) return option_value;
                if (option_fault == PEER_CHANGED && option_writes == 1) return 2;
                return l2_trial ? 0 : 0xc00;
            }
            assert(cal_trial && !down_writes && !settle && phase < 3);
            assert(gate == 0x10141 && level == 0x15 && source == 0x33 && input == 7);
            assert(ctrl_reads == (phase == 0 ? 10U : phase == 1 ? 21U : 22U));
            assert(pulse == (phase ? 3U : 0U) && soft == 15);
            assert(resets == (phase == 2 ? 9U : 0U) && nak == (phase == 2));
            if (phase == 2)
                assert(programmed == 83 && lock_polls[0] == 3 && lock_polls[1] == 2 && lock_polls[2] == 2);
            assert(p == (settings_reads % 2 ? apb + 0x1078 : status + 0x10));
            assert(pmu_checks > settings_check);
            settings_check = pmu_checks;
            assert(settings_delay == (settings_reads + 2) / 4);
            settings_reads++;
            if (fault == LEVEL_INVALID && accesses == inject) return ~0U;
            if (option_trial || gen3_trial || hold_trial || port_cal_trial) {
                u32 base = p == status + 0x10 ? 0xc00 : 0;
                return bad_baseline == 2 * phase + 1 + (p == apb + 0x1078) ? base ^ 1 : base;
            }
            u32 value = p == status + 0x10 ? 0x112233 + phase * 0x11111111 : phase;
            return settings_reads == settings_drift ? value ^ 1 : value;
        }
        if (p == apb + 0x54 || p == apb + 0x80 || p == apb + 0x3a0 ||
            p == apb + 0x3a4 || p == apb + 0x3d8) {
            bool early_clear = cal_trial && resets == 9 && p == apb + 0x3d8 && !settle;
            assert(reset_trial && gate == 0x10141);
            assert(early_clear || source == (settle ? 7U : 0x33U));
            assert(early_clear || settle || (input == 7 && level == 0x15));
            ctrl_reads++;
            if (fault == LEVEL_INVALID && accesses == inject) return ~0U;
            if (p == apb + 0x54) return fault == ACTIVE;
            if (p == apb + 0x3a0) return 0;
            if (p == apb + 0x3a4) return fault == RESET_BUSY ? 13 : soft;
            if (p == apb + 0x80) return fault == TYPE ? 3 : 4;
            if (option_trial && settings_reads == 27 && !option_end) {
                option_end = accesses;
                pmu_end = pmu_checks;
            }
            return nak || fault == NAK || (fault == RESET_DRIFT && pulse);
        }
        if (fault == LEVEL_INVALID && accesses == inject) return ~0U;
        if (cal_trial && p == pma + 0x1350) {
            assert(resets == 6 && programmed == 72);
            return 0xa4;
        }
        if (pma_trial) {
            if (p == pma + 0xc) return settle ? 0xa : fault == PMA_BUSY;
            if (p == pma + 0x204) return state204;
            if (p == pma + 0x208) return settle ? (fault == DOWN_BAD ? 0 : 0xff) : 0;
            if (p == pma + 0x580) return settle ? 0xa : 2;
            if (p == pma + 0xa80 && settle && fault == STALE_LOCK) return 1;
            if (cal_trial && resets == 9 && !down_writes) {
                int index = p == pma + 0xa80 ? 0 : p == pma + 0x15c0 ? 1 : p == pma + 0x140c ? 2 : -1;
                if (index >= 0) {
                    assert(input == 7 && nak && source == 0x33);
                    if (index) assert(lock_polls[index - 1] == 2);
                    if (index == 0 && lock_polls[2] &&
                        (fault == LATE_PLL_LOSS || cal_fault == LATE_PLL_LOSS)) return 0;
                    if (!lock_polls[index]++ || fault == PLL_TIMEOUT + (unsigned)index ||
                        cal_fault == PLL_TIMEOUT + (unsigned)index) return 0;
                    return (u32[]){1, 0x10, 0x80}[index];
                }
            }
        }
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
static bool valid_poll(void *p)
{
    return p == status + 0x34 || (cal_trial && resets == 9 &&
            (p == pma + 0xa80 || p == pma + 0x15c0 || p == pma + 0x140c));
}
#define readl_poll_timeout(addr, val, condition, delay, limit) ({ \
    assert(valid_poll(addr) && delay == 10 && limit == 100000); \
    int err = -ETIMEDOUT; \
    for (int i = 0; i < 4; i++) { \
        (val) = readl(addr); \
        if (condition) { err = 0; break; } \
    } \
    err; \
})
struct shiba_phy_io;
struct shiba_phy_pll_trace;
static int measure_timing(const struct shiba_phy_io *, const struct shiba_phy_pll_trace *);
"""
cases = r"""
static int measure_timing(const struct shiba_phy_io *regs, const struct shiba_phy_pll_trace *t)
{
    timing_active = true;
    int ret = shiba_timing_cycle(regs, t);
    timing_active = false;
    return ret;
}

static void dbi_run(enum fault which, int result, unsigned count)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    dbi_trial = true;
    fault = which;
    dbi_res.start = which == DBI_BASE ? 0x13400004 : 0x13400000;
    dbi_res.len = which == DBI_SIZE ? 0x380000 : 0x381000;
    dbi_reads = eq_reads = dbi_checks = dbi_waits = 0;
    sets = clears = reads = waited = samples = reports = errors = 0;
    pmu.value = 0xc0;
    enum shiba_wlan_action action = eq_trial ? SHIBA_WLAN_DBI_EQ : SHIBA_WLAN_DBI_CAP;
    if (port_trial) action = SHIBA_WLAN_ROOT_PORT;
    assert(shiba_wlan_perst_test(&port, &elbi, action) == result);
    assert(!rst.taken && !en.taken && !claims && !mapped && !low && waited == 1);
    assert(dbi_reads + eq_reads == count && pmu.value == 0xc0);
    assert(reports == (result ? 0 : port_trial ? 4 : 2));
    if (!result && port_trial) {
        assert(dbi_checks == 23 && samples == 12 && !errors);
        assert(!strcmp(info[0], "DBI port headers 0040=00015001 0070=00420010 0034=40 samples=2\n"));
        assert(!strcmp(info[1], "DBI port link 0044=00000000 007c=00000013 0098=00000005 00a0=00000003\n"));
        assert(!strcmp(info[2], "DBI port timing 08bc=00000000 0b40=0000001a 0b44=000000ea\n"));
        assert(!strcmp(info[3], "PHY isolated again, pll=00010140 status=00000000 level=00000000 source=00000007\n"));
    }
    if (!result && !port_trial) {
        char line[80];
        if (eq_trial)
            snprintf(line, sizeof(line), "DBI Gen3 0890=%08x samples=2 0034=40 checks=4\n", eq_word[0]);
        else
            snprintf(line, sizeof(line), "DBI capability 0034=%02x samples=2\n", dbi_word[0] & 0xff);
        assert(dbi_checks == count + 1 && samples == 12 && !errors && !strcmp(info[0], line));
        assert(!strcmp(info[1], "PHY isolated again, pll=00010140 status=00000000 level=00000000 source=00000007\n"));
    }
    if (which == BASE_TYPE || which == BASE_NAK || (which >= NO_DBI && which <= MAP_EQ))
        assert(!sets && !clears);
    else
        assert(sets == 1 && clears == (which == CLEAR_ONCE ? 2U : 1U));
    dbi_trial = false;
}
static void dbi_test(enum fault which, u32 a, u32 b, int result, unsigned count)
{
    dbi_word[0] = a;
    dbi_word[1] = b;
    dbi_run(which, result, count);
}
static void root_port_test(void)
{
    const u32 values[] = {0x40, 0x15001, 0x420010, 0, 0x13, 5, 3, 0, 26, 0xea, 0x40};
    port_trial = true;
    for (unsigned i = 0; i < 22; i++) port_values[i] = values[i % 11];
    dbi_run(OK, 0, 22);
    for (unsigned i = 0; i < 22; i++) {
        port_values[i] = ~0U;
        dbi_run(OK, -EIO, i + 1);
        if (i >= 10) {
            port_values[i] = values[i % 11] ^ BIT(31);
            dbi_run(OK, -EAGAIN, i + 1);
        }
        port_values[i] = values[i % 11];
    }
    port_values[0] = 0x44;
    dbi_run(OK, -EAGAIN, 1);
    port_values[0] = values[0];
    port_values[1] = 0x5005;
    dbi_run(OK, -ENODEV, 2);
    port_values[1] = values[1];
    const u32 wrong_headers[] = {0x420001, 0x410010, 0x020010};
    for (unsigned i = 0; i < 3; i++) {
        port_values[2] = wrong_headers[i];
        dbi_run(OK, -ENODEV, 3);
    }
    port_values[2] = values[2];
    for (inject = 1; inject <= 23; inject++) {
        dbi_run(DBI_RESET, -EBUSY, inject - 1);
        dbi_run(DBI_RADIO, -EBUSY, inject - 1);
    }
    for (inject = 2; inject <= 26; inject++)
        dbi_run(DBI_PMU, -EIO, inject == 2 ? 0 : inject - 3 - (inject >= 15));
    for (inject = 1; inject <= 12; inject++)
        dbi_run(DBI_CLOCK, inject > 8 ? -EAGAIN : -EBUSY, (inject - 1) / 4 * 11);
    dbi_run(CLAIM_DBI, -EBUSY, 0);
    dbi_run(MAP_DBI, -ENOMEM, 0);
    dbi_run(CLEAR_ONCE, -EAGAIN, 22);
    dbi_run(LATE_PIN, -EBUSY, 22);
    port_trial = false;
    printf("DBI root port passed paired reads and 126 failure cases.\n");
}
static void eq_test(void)
{
    eq_trial = true;
    for (unsigned i = 0; i < 4; i++) dbi_word[i] = 0x12340040;
    const u32 values[] = {0, 0x12000, 0x81000200};
    for (unsigned i = 0; i < 3; i++) {
        eq_word[0] = eq_word[1] = values[i];
        dbi_run(OK, 0, 6);
    }
    for (unsigned i = 0; i < 4; i++) {
        unsigned count = 1 + i + (i + 1) / 2;
        dbi_word[i] = ~0U;
        dbi_run(OK, -EIO, count);
        dbi_word[i] = 0;
        dbi_run(OK, -EINVAL, count);
        dbi_word[i] = i ? 0x12340140 : 0x12340044;
        dbi_run(OK, -EAGAIN, count);
        dbi_word[i] = 0x12340040;
    }
    for (unsigned i = 0; i < 2; i++) {
        eq_word[i] = ~0U;
        dbi_run(OK, -EIO, 2 + 3 * i);
        eq_word[i] = 0x12000;
    }
    eq_word[1] |= 1U << 31;
    dbi_run(OK, -EAGAIN, 6);
    eq_word[1] = eq_word[0];
    dbi_run(BASE_TYPE, -EBUSY, 0);
    dbi_run(BASE_NAK, -EBUSY, 0);
    for (enum fault f = NO_DBI; f <= MAP_EQ; f++)
        dbi_run(f, f == CLAIM_DBI ? -EBUSY : f >= MAP_DBI ? -ENOMEM : -ENODEV, 0);
    for (inject = 1; inject <= 7; inject++) {
        dbi_run(DBI_RESET, -EBUSY, inject - 1);
        dbi_run(DBI_RADIO, -EBUSY, inject - 1);
    }
    /* PMU reads guard the clocks, three DBI accesses, then repeat and recheck. */
    const unsigned before_fault[] = {0, 0, 1, 2, 3, 3, 4, 5, 6};
    for (inject = 2; inject <= 10; inject++)
        dbi_run(DBI_PMU, -EIO, before_fault[inject - 2]);
    for (inject = 1; inject <= 12; inject++)
        dbi_run(DBI_CLOCK, inject > 8 ? -EAGAIN : -EBUSY, (inject - 1) / 4 * 3);
    dbi_run(CLEAR_ONCE, -EAGAIN, 6);
    dbi_run(LATE_PIN, -EBUSY, 6);
    eq_trial = false;
    printf("DBI Gen3 bracketed reads passed three stable values and 60 fault cases.\n");
}
static void test(enum fault which, int result, unsigned set, unsigned clear, unsigned words)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    fault = which;
    soc.start = 0x13130000 + (fault == SOC_RANGE ? 4 : 0);
    dbg.len = fault == DBG_RANGE ? 0xc000 : 0xd000;
    sets = clears = reads = waited = samples = reports = errors = 0;
    pmu.value = fault == BUSY ? 1 : fault == OTHER_BASE ? 0x400 : 0xc0;
    if (fault == BIT10_ISOLATED) pmu.value = 0x4c0;
    if (fault == BIT10_ACTIVE) pmu.value = 0x4c1;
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
    else if (fault == BIT10_ON_BYPASS) {
        assert(pmu.value == 0x4c0 && errors == 1);
        assert(strstr(messages[0], "restore=-5 pmu=000000c0/000004c1"));
    } else if (fault == BIT10_ISOLATED) assert(pmu.value == 0x4c0);
    else if (fault == BIT10_ACTIVE) assert(pmu.value == 0x4c1);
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
static void check_gen3_cycle(int ret, bool restored)
{
    if (bad_baseline) {
        assert(ret == -EBUSY && !gen3_writes && !gen3_guards);
    } else if (gen3_fault == GEN3_OK) {
        assert(!ret && !errors && reports == (restored ? 5U : 8U));
        assert(gen3_writes == 2 && gen3_live == 0x2001);
        assert(gen3_guards == 29 && gen3_reads == 72 && gen3_delays == 3);
        assert(!strcmp(info[0], "PMA settings c710=00000c00/00000c00/00000c00 "
                                "1078=00000000/00000000/00000000 pairs=3\n"));
        assert(!strcmp(info[1], "PMA Gen3 cycle 0890=00002001/00012000/00002001 0034=40 checks=24\n"));
        if (restored) assert(!strcmp(info[4], "PMA cal isolation=000000c0 analog=skipped\n"));
        return;
    } else if (gen3_fault == GEN3_FOREIGN) {
        assert(ret == -EIO && gen3_writes == 1 && gen3_live == 0x12080);
    } else if (gen3_fault == GEN3_STUCK) {
        assert(ret == -EIO && gen3_writes == 3 && gen3_live == 0x12000);
    } else {
        assert(gen3_live == 0x2001);
        if (gen3_fault == GEN3_RETRY)
            assert(ret == -EAGAIN && gen3_writes == 3);
        else if (gen3_fault == GEN3_DROP || gen3_fault == GEN3_REVERT)
            assert(gen3_writes == 1);
        else if (gen3_fault == GEN3_BIT0 || gen3_fault == GEN3_BIT16)
            assert(ret == -EIO && gen3_writes == 2 && gen3_reads == 72);
        else {
            assert(gen3_injected);
            assert(gen3_writes == (gen3_fault >= GEN3_PMU && inject == 1 ? 0U : 2U));
        }
    }
    assert(ret < 0 && errors && !reports);
}
static void input_test(enum shiba_wlan_action mode, enum fault which, const char *sequence)
{
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    l2_trial = mode == SHIBA_WLAN_L2;
    option_trial = l2_trial || mode == SHIBA_WLAN_EXIT;
    option_value = l2_trial ? 0xc00 : 0;
    option_writes = option_start = option_end = pmu_start = pmu_end = 0;
    gating_trial = mode == SHIBA_WLAN_GATING;
    gating_reads = gating_waits = enable_checks = 0;
    gen3_trial = mode == SHIBA_WLAN_EQ_CYCLE;
    gen3_pending = gen3_active = gen3_injected = false;
    gen3_reads = gen3_writes = gen3_guards = gen3_delays = 0;
    gen3_live = 0x2001;
    seq_trial = mode == SHIBA_WLAN_SEQUENCE;
    hold_trial = mode == SHIBA_WLAN_L2_HOLD || seq_trial;
    hold_l2 = 0xc00;
    hold_open = hold_closed = 0;
    hold_exit = hold_writes = hold_reads = hold_retries = 0;
    hold_injected = false;
    memset(hold_order, 0, sizeof(hold_order));
    memset(hold_seen, 0, sizeof(hold_seen));
    timing_trial = mode == SHIBA_WLAN_PORT_TIMING;
    timing_hit = training_checked = false;
    aux_live = 0x4c;
    l1_live = 0xd2;
    timing_reads = timing_pins = timing_pmu = timing_waits = timing_writes = 0;
    bridge_trial = mode == SHIBA_WLAN_BRIDGE;
    bridge_reads = 0;
    port_cal_trial = mode == SHIBA_WLAN_PORT_CAL || timing_trial || bridge_trial;
    cal_eq_trial = mode == SHIBA_WLAN_CAL_EQ || gen3_trial || seq_trial || port_cal_trial;
    if (cal_eq_trial) {
        dbi_res.start = which == DBI_BASE ? 0x13400004 : 0x13400000;
        dbi_res.len = which == DBI_SIZE ? 0x380000 : 0x381000;
        for (unsigned i = 0; i < 4; i++) dbi_word[i] = 0x12340040;
        eq_word[0] = eq_word[1] = eq_fault == EQ_BASE ? 0x12000 : 0x2001;
        dbi_reads = dbi_waits = dbi_checks = eq_reads = 0;
        eq_failed = false;
        cal_reads = cal_waits = cal_guards = 0;
    }
    cal_trial = mode == SHIBA_WLAN_CAL || option_trial || gating_trial || cal_eq_trial || hold_trial;
    pma_trial = cal_trial || mode == SHIBA_WLAN_DOWN;
    reset_trial = mode == SHIBA_WLAN_RESET || pma_trial;
    resets = programmed = down_writes = down_delays = settle = nak = nak_clears = state204 = 0;
    down_samples = post_down_reads = post_down_delay = 0;
    post_step = post_gap = restore_writes = 0;
    memset(lock_polls, 0, sizeof(lock_polls));
    settings_reads = settings_delay = settings_check = 0;
    pcs_res.start = which == PCS_RANGE ? 0x13150000 : 0x13140000;
    pcs_res.len = which == PCS_SIZE ? 0x1000 : 0x5000;
    bool success = which == INPUT_OK || (!powered && !reset_trial && which == INPUT_LOCK);
    bool restored = which == DOWN_PMU && !post_fail && !blocked_cleanup();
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
    int ret;
    if (powered) {
        assert(mode == SHIBA_WLAN_SOURCE || mode == SHIBA_WLAN_RESET ||
               mode == SHIBA_WLAN_CAL || mode == SHIBA_WLAN_SEQUENCE);
        assert(!clkreq.taken && !rst.taken && !en.taken);
#ifdef HOST_RETAIN_LINK
        bit10_result = exercise_link();
        return;
#endif
        clkreq.taken = rst.taken = en.taken = low = waited = 1;
        pin_step = 0;
#ifdef HOST_BIT10
        assert(mode == SHIBA_WLAN_SEQUENCE);
        mode = TEST_ACTION;
#endif
        ret = shiba_wlan_phy_trial(&port, &rst, &en, &clkreq, mode);
        assert(rst.taken && en.taken && clkreq.taken && low);
        clkreq.taken = rst.taken = en.taken = low = 0;
#ifdef HOST_BIT10
        bit10_result = ret;
        return;
#endif
        if (pin_fail) {
            assert(ret < 0 && pin_step >= pin_fail && !reports && !mapped && !claims);
            assert(pmu.value == 0xc0 && !level && gate == 0x10140 && source == 7 && input == 4);
            assert(soft == 15);
            joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = false;
            return;
        }
    } else {
        ret = shiba_wlan_perst_test(&port, &elbi, mode);
    }
    assert(!rst.taken && !en.taken && !claims && !mapped && !low && pmu.value == 0xc0);
    if ((which >= BASE_TYPE && which <= MAP_CTRL) || (which >= OTHER_EP && which <= MAP_PCS) ||
        (cal_eq_trial && which >= NO_DBI && which <= MAP_EQ)) {
        assert(ret < 0 && !sets && !clears && !steps && !pulse && !reports);
        if (cal_eq_trial) assert(!dbi_reads && !eq_reads && !cal_reads);
        cal_eq_trial = false;
        joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = false;
        return;
    }
    assert(sets == 1 && clears && waited == 1);
    if (hold_trial) {
        if (which == STUCK_SOURCE || which == STUCK_INPUT || which == DROP_CLOSE) {
            assert(ret < 0 && errors && !reports && !strcmp(order, sequence));
            assert(!strcmp(hold_order, "Ll") && hold_l2 == 0xc00 && !hold_exit && gen3_live == 0x2001);
            assert(!nak && nak_clears == 1 && programmed == 83);
            if (which == DROP_CLOSE) assert(down_writes == 10 && settle == 1);
            else assert(!down_writes && !settle);
            joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = false;
            cal_eq_trial = hold_trial = seq_trial = false;
            return;
        }
        assert(!nak && !level && gate == 0x10140 && input == 4 && source == 7);
        assert(steps && sequence && !strcmp(order, sequence));
        assert(nak_clears == 1 && programmed == 83 && down_writes == 10 && settle == 1);
        if (restored)
            assert(access_lost && restore_writes == 1 && post_step == 4 * POST_COUNT && down_samples == 7);
        if (seq_trial) assert(dbi_reads == 4 && eq_reads == 2 && dbi_waits == 2);
        if (hold_fault == HOLD_OK && !bad_baseline) {
            assert(!ret && !errors && reports == (restored ? 5U : 8U));
            assert(!strcmp(hold_order, seq_trial ? "LXGgxl" : "Ll"));
            assert(hold_open == 2 && hold_closed == (seq_trial ? 3U : 2U));
            for (unsigned i = 0; i <= hold_writes; i++) {
                assert(hold_seen[i][0] >= 2 && hold_seen[i][1] >= 2);
                if (seq_trial && (i == 0 || (i >= 2 && i <= 4)))
                    assert(hold_seen[i][2] >= 2 && hold_seen[i][3] >= 4);
            }
            assert(!strcmp(info[1], seq_trial ?
                "PMA sequence c710=00000f00/00000c00 1078=00000001/00000000 0890=00012000/00002001 checks=24\n" :
                "PMA hold c710=00000f00/00000f00/00000c00 1078=00000000/00000000 input=07/04\n"));
        } else {
            assert(ret < 0 && errors && !reports && (bad_baseline || hold_injected));
            if (bad_baseline) assert(!hold_writes);
            if (hold_fault == HOLD_STUCK || hold_fault == HOLD_RETRY) assert(hold_retries == 2);
        }
        for (unsigned i = 0; i < 3; i++) {
            u32 expected = (u32[]){0xc00, 0, 0x2001}[i];
            if (inject == i + 1 && (hold_fault == HOLD_STUCK || hold_fault == HOLD_FOREIGN))
                expected = (u32[]){0xf00, 1, 0x12000}[i] ^ (hold_fault == HOLD_FOREIGN ? 0x80 : 0);
            assert(((u32[]){hold_l2, hold_exit, gen3_live})[i] == expected);
        }
        joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = false;
        cal_eq_trial = hold_trial = seq_trial = false;
        return;
    }
    if (cal_eq_trial) {
        assert(!nak && !level && gate == 0x10140 && input == 4 && source == 7);
        if (port_cal_trial) {
            if (early_lane_fault) {
                assert(ret == (early_lane_fault <= ARRAY_SIZE(lane_order) ? -EIO : -EAGAIN));
                assert(errors && !reports && dbi_reads == early_lane_fault && !eq_reads);
                assert(!cal_reads && !steps && !pulse && !programmed && !down_writes);
                port_cal_trial = cal_eq_trial = cal_trial = pma_trial = reset_trial = false;
                joint_trial = gate_trial = source_trial = false;
                return;
            }
            int bridge_error = bridge_fault == B_IO ? -EIO : bridge_fault == B_TYPE ? -ENODEV : -EAGAIN;
            if (bridge_trial && bridge_fault != B_OK && inject <= 60) {
                assert(ret == bridge_error && errors && !reports && bridge_reads == inject);
                assert(!cal_reads && !steps && !pulse && !programmed && !down_writes);
                bridge_trial = port_cal_trial = cal_eq_trial = cal_trial = pma_trial = reset_trial = false;
                joint_trial = gate_trial = source_trial = false;
                return;
            }
            assert(dbi_reads == (bridge_trial ? 60U : 26U) && !eq_reads && dbi_waits == 2);
            if (timing_trial && timing_fault == T_IDLE) {
                assert(ret == -EBUSY && errors && !reports && !cal_reads && !timing_writes);
                assert(!steps && !pulse && !programmed && !down_writes);
                port_cal_trial = cal_eq_trial = cal_trial = pma_trial = reset_trial = false;
                joint_trial = gate_trial = source_trial = false;
                return;
            }
            assert(steps && sequence && !strcmp(order, sequence));
            assert(nak_clears == 1 && programmed == 83 && down_writes == 10 && settle == 1);
            if (restored)
                assert(access_lost && restore_writes == 1 && post_step == 4 * POST_COUNT && down_samples == 7);
            if (bridge_trial) {
                if (bridge_fault != B_OK) {
                    assert(ret == bridge_error && errors && !reports && bridge_reads == inject);
                } else if (eq_fault != EQ_OK) {
                    assert(ret == (eq_fault == EQ_RADIO ? -EBUSY : -EIO) && errors && !reports);
                    assert(eq_failed && cal_guards == inject - 1);
                } else {
                    assert(!ret && !errors && reports == (restored ? 20U : 23U));
                    assert(cal_reads == 78 && cal_guards == 63 && cal_waits == 1 && bridge_reads == 120);
                    assert(!strcmp(info[9], "DBI idle bridge 0004=10000004 0008=10000008 000c=00010000 0010=10000010 0014=10000014 samples=2\n"));
                    assert(!strcmp(info[10], "DBI idle windows 0018=10000018 001c=1000001c 0020=10000020 0024=10000024 0028=10000028 002c=1000002c\n"));
                    assert(!strcmp(info[11], "DBI idle control 0030=10000030 0038=10000038 003c=1000003c\n"));
                    assert(!strcmp(info[12], "DBI idle outbound 300004=10300004 300204=10300204 300404=10300404\n"));
                    assert(!strcmp(info[13], "DBI cal bridge 0004=80000004 0008=80000008 000c=00810000 0010=80000010 0014=80000014 samples=2\n"));
                    assert(!strcmp(info[14], "DBI cal windows 0018=80000018 001c=8000001c 0020=80000020 0024=80000024 0028=80000028 002c=8000002c\n"));
                    assert(!strcmp(info[15], "DBI cal control 0030=80000030 0038=80000038 003c=8000003c\n"));
                    assert(!strcmp(info[16], "DBI cal outbound 300004=80300004 300204=80300204 300404=80300404\n"));
                }
                bridge_trial = false;
            } else if (timing_trial) {
                assert(cal_reads == 44 && cal_guards == 29 && cal_waits == 1);
                if (timing_fault == T_OK) {
                    assert(!ret && !errors && reports == (restored ? 13U : 16U));
                    assert(timing_reads == 268 && timing_waits == 6 && timing_writes == 4);
                    assert(timing_pmu == 178 && timing_pins == 356);
                    assert(!strcmp(info[9], "DBI timing 0b40=4c/1a/1a/1a/4c 0b44=d2/d2/ea/d2/d2 08bc=0 pairs=7\n"));
                } else {
                    assert(ret < 0 && errors && !reports);
                    if (timing_fault == T_CAL) assert(!timing_writes && ret == -EBUSY);
                    else assert(timing_hit);
                }
                if (timing_fault == T_FOREIGN || timing_fault == T_OVERRIDE)
                    assert(timing_writes == inject);
                else if (timing_fault == T_STUCK) assert(timing_writes == inject + 1);
                else assert(aux_live == 0x4c && l1_live == 0xd2);
            } else if (bad_baseline) {
                assert(ret == -EBUSY && errors && !reports && !cal_reads);
            } else if (eq_fault == EQ_OK) {
                assert(!ret && !errors && reports == (restored ? 12U : 15U));
                assert(cal_reads == 44 && cal_guards == 29 && cal_waits == 1);
                assert(!strcmp(info[1], "DBI idle headers 0040=c9c35001 0070=00420010 0034=40 samples=2\n"));
                assert(!strcmp(info[4], "DBI idle lanes 0710=00010120 080c=000001f0\n"));
                assert(!strcmp(info[5], "DBI cal headers 0040=c9c35001 0070=00420010 0034=40 samples=2\n"));
                assert(!strcmp(info[8], "DBI cal lanes 0710=00010100 080c=000000f0\n"));
            } else {
                unsigned offset = (inject - 1) % 19;
                bool busy = eq_fault == EQ_RADIO || (eq_fault == EQ_MMIO && (offset == 4 || offset == 5));
                int error = eq_fault == EQ_CAP || eq_fault == EQ_CHANGE ? -EAGAIN : busy ? -EBUSY : -EIO;
                assert(ret == error && eq_failed && errors && !reports);
                if (eq_fault == EQ_PMU || eq_fault == EQ_RADIO) assert(cal_guards == inject - 1);
                else assert(cal_reads == inject);
            }
            port_cal_trial = cal_eq_trial = cal_trial = pma_trial = reset_trial = false;
            joint_trial = gate_trial = source_trial = false;
            return;
        }
        assert(dbi_reads == 4 && eq_reads == 2 && dbi_waits == 2);
        if (eq_fault == EQ_BASE) {
            assert(ret == -EAGAIN && errors && !reports && !cal_reads && !steps && !pulse);
        } else {
            assert(steps && sequence && !strcmp(order, sequence));
            assert(nak_clears == 1 && programmed == 83 && down_writes == 10 && settle == 1);
            if (restored)
                assert(access_lost && restore_writes == 1 && post_step == 4 * POST_COUNT && down_samples == 7);
            if (gen3_trial) {
                assert(cal_reads == 48 && cal_guards == 18 && cal_waits == 2);
                check_gen3_cycle(ret, restored);
            } else if (eq_fault == EQ_OK) {
                assert(!ret && !errors && reports == (restored ? 5U : 8U));
                assert(cal_reads == 48 && cal_guards == 18 && cal_waits == 2);
                assert(!strcmp(info[0], settings_log));
                assert(!strcmp(info[1], "PMA Gen3 0890=00002001/00000000/81002001 pairs=3 0034=40 checks=12\n"));
                if (restored) assert(!strcmp(info[4], "PMA cal isolation=000000c0 analog=skipped\n"));
            } else {
                int offset = ((inject - 1) % 24) % 9;
                bool busy = eq_fault == EQ_RADIO || (eq_fault == EQ_MMIO && (offset == 4 || offset == 5));
                int error = eq_fault == EQ_CAP || eq_fault == EQ_CHANGE ? -EAGAIN : busy ? -EBUSY : -EIO;
                assert(ret == error && eq_failed && errors && !reports);
                if (eq_fault == EQ_PMU || eq_fault == EQ_RADIO) assert(cal_guards == inject - 1);
                else assert(cal_reads == (eq_fault == EQ_CHANGE ? inject * 24 : inject));
            }
        }
        joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = cal_eq_trial = false;
        return;
    }
    if (gating_trial) {
        assert(!nak && !level && gate == 0x10140 && input == 4 && source == 7);
        if (gating_fault == GATING_OK) {
            assert(!ret && !errors && reports == (restored ? 5U : 8U));
            assert(gating_reads == 8 && gating_waits == 4 && !strcmp(order, sequence));
            assert(!strcmp(info[0], settings_log));
            assert(!strcmp(info[1], "PMA gating c800=00000000/00000421/00000022/00000300 pairs=4\n"));
            if (restored) assert(!strcmp(info[4], "PMA cal isolation=000000c0 analog=skipped\n"));
        } else {
            int error = gating_fault == GATING_DRIFT ? -EAGAIN : gating_fault == GATING_RADIO ? -EBUSY : -EIO;
            assert(ret == error && errors && !reports);
            assert(gating_reads == inject - (gating_fault == GATING_PMU || gating_fault == GATING_RADIO));
            assert(pulse == (inject <= 2 ? 0U : 3U));
        }
        bool calibrated = gating_fault == GATING_OK || inject > 4;
        assert(nak_clears == calibrated && down_writes == (calibrated ? 10U : 0U));
        if (restored && calibrated)
            assert(access_lost && restore_writes == 1 && post_step == 4 * POST_COUNT && down_samples == 7);
        joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = gating_trial = false;
        return;
    }
    if (option_trial) {
        assert(!nak && nak_clears == 1 && input == 4 && source == 7 && !level && gate == 0x10140);
        assert(down_writes == 10 && input_writes == 2 && !strcmp(order, sequence));
        if (restored)
            assert(access_lost && restore_writes == 1 && post_step == 4 * POST_COUNT && down_samples == 7);
        if (bad_baseline || option_fault != NORMAL) {
            assert(ret < 0 && !reports && errors);
            if (bad_baseline) assert(!option_writes);
            if (option_fault == DROP_SET || option_fault == FOREIGN_WORD) assert(option_writes == 1);
            if (option_fault == PEER_CHANGED || option_fault == REVERT_DRIFT) assert(option_writes == 2);
            if (option_fault == RETRY_REVERT || option_fault == STUCK_REVERT) assert(option_writes == 3);
        } else {
            assert(!ret && !errors && reports == (restored ? 5U : 8U));
            assert(option_writes == 2 && settings_reads == 27 && option_end && pmu_end);
            assert(!strcmp(info[0], "PMA settings c710=00000c00/00000c00/00000c00 "
                                    "1078=00000000/00000000/00000000 pairs=3\n"));
            assert(!strcmp(info[1], l2_trial ?
                   "PMA cycle c710=00000f00/00000c00 1078=00000000/00000000 input=07 source=33\n" :
                   "PMA cycle c710=00000c00/00000c00 1078=00000001/00000000 input=04 source=07\n"));
            if (restored) assert(!strcmp(info[4], "PMA cal isolation=000000c0 analog=skipped\n"));
        }
        if (option_fault != STUCK_REVERT && option_fault != FOREIGN_WORD)
            assert(option_value == (l2_trial ? 0xc00U : 0U));
        joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = option_trial = false;
        return;
    }
    if (settings_drift) {
        assert(ret == -EAGAIN && !reports && errors);
        assert(settings_reads == settings_drift);
        assert(pulse == (settings_drift > 4 ? 3U : 0U));
        assert(!nak && !level && gate == 0x10140 && source == 7 && input == 4);
        assert(resets == (settings_drift > 8 ? 9U : 0U));
        assert(down_writes == (settings_drift > 8 ? 10U : 0U));
        if (restored) assert(access_lost && restore_writes == 1 && post_step == 4 * POST_COUNT);
        joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = false;
        return;
    }
    if (cal_trial && (success || (restored && !cal_fault))) {
        assert(settings_reads == 12 && settings_delay == 3);
        if (reports) assert(!strcmp(info[0], settings_log));
    }
    if (!cal_trial) assert(!settings_reads);
    if (restored) {
        assert(access_lost && !nak && down_writes == 10 && input_writes == 2);
        assert(programmed == (cal_trial ? 83U : 0U) && resets == (cal_trial ? 9U : 0U));
        assert(nak_clears == cal_trial);
        if (cal_trial && !cal_fault)
            assert(lock_polls[0] == 3 && lock_polls[1] == 2 && lock_polls[2] == 2);
        assert(post_step == 4 * POST_COUNT && restore_writes == 1 && down_samples == 7);
        assert(post_down_reads == 2 && post_down_delay == 1 && !level && gate == 0x10140);
        assert(sequence && !strcmp(order, sequence));
        assert(clears == (cleanup == ISOLATION_RETRY ? 2U : 1U));
        assert(cleanup == CLEAN && !cal_fault ? !ret && !errors : ret < 0);
        if (cal_fault) {
            assert(ret == -ETIMEDOUT && !reports && errors);
            assert(strstr(messages[0], "calibration=-110 clocks=restored"));
        } else if (cleanup == CLEAN || cleanup == RELEASE_FAILED) {
            assert(reports == 2U + 2 * cal_trial);
            if (cal_trial)
                assert(!strcmp(info[1], "PMA calibration pll=1 cdr=10 offset=80 pending=0\n"));
            assert(!strcmp(info[2 * cal_trial], "PMA clocks pmu=000000c1 gate=00010140 status=00000000 "
                                            "level=00000014/00000000 source=00000007 samples=2+2\n"));
            assert(!strcmp(info[1 + 2 * cal_trial], cal_trial ? "PMA cal isolation=000000c0 analog=skipped\n" :
                                                           "PMA down isolation=000000c0 analog=skipped\n"));
        } else {
            assert(!reports);
        }
        joint_trial = gate_trial = source_trial = reset_trial = pma_trial = cal_trial = false;
        return;
    }
    assert(success ? !ret : ret < 0);
    assert(reports == (success ? 4U + reset_trial + pma_trial + cal_trial : 0) && !!errors == !success);
    assert(soft == (which == RESET_STUCK ? 13U : 15U));
    if (which == RESET_STUCK) assert(strstr(messages[0], "reset release unconfirmed"));
    if (pma_trial && (which == STUCK_SOURCE || which == STUCK_INPUT)) {
        assert(!down_writes && !settle && !nak);
        if (cal_trial) assert(resets == 9 && programmed == 83 && nak_clears == 1);
    } else if (pma_trial && resets) {
        assert(resets == 9 && programmed == 83 && down_writes == 10 && settle == 1);
        assert(!nak || which == DROP_CLEAR_NAK);
        if (which == RETRY_NAK || which == DROP_CLEAR_NAK) assert(nak_clears == 2);
    }
    if (pma_trial && success) {
        assert(settle == 1 && down_writes == 10 && input_writes == 2 && !nak);
        assert(resets == (cal_trial ? 9U : 0U));
        if (cal_trial)
            assert(nak_clears == 1 && lock_polls[0] == 3 &&
                   lock_polls[1] == 2 && lock_polls[2] == 2);
        assert(strstr(info[4 + cal_trial], cal_trial ? "PMA cal pll=1 cdr=10 offset=80 down=0a/03/ff/0a lock=0" :
                                          "PMA down pll=0 cdr=0 offset=0 down=0a/00/ff/0a lock=0"));
        assert(strstr(info[5 + cal_trial], "PHY isolated again"));
    } else if (reset_trial && success) {
        assert(pulse == 3 && dwell == 2 && ctrl_reads == 21);
        assert(strstr(info[3], "ELBI 03a4 writes=0f/0d/0f released=0f setup=04/00 0a80=00000000"));
        assert(strstr(info[4], "PHY isolated again"));
    }
    if (sequence) assert(!strcmp(order, sequence));
    if (which == LEVEL_INVALID) assert(accesses >= inject);
    if (which == JOINT_PMU) assert(pmu_checks >= inject);
    if (which == DOWN_BAD) assert(strstr(messages[0], "0208=0 "));
    if (which == STALE_LOCK) assert(strstr(messages[0], "0a80=1"));
    if (down_fault()) {
        assert(ret == -EHOSTDOWN && access_lost && !nak && down_writes == 10);
        bool checked = which == DOWN_PMU && !blocked_cleanup();
        if (cal_fault == RETRY_NAK) assert(nak_clears == 2 && !post_down_reads);
        if (cal_fault == CAL_RADIO) assert(!lock_polls[0] && !post_down_reads);
        assert(post_step == (checked ? (post_fail ? post_fail : 4 * POST_COUNT) : 0));
        assert(restore_writes == (checked && (!post_fail || post_fail > 2 * POST_COUNT)));
        assert(down_samples == 3 + (post_step + POST_COUNT - 1) / POST_COUNT);
        assert(post_down_reads == (unsigned)down_gate_read() + down_gate_clear());
        assert(post_down_delay == down_gate_clear());
        if (down_gate_clear()) {
            const char *expected = which == DOWN_NO_CLEAR ? "00010141/00010141 unconfirmed" :
                which == DOWN_BAD_READBACK ? "00010141/ffffffff unconfirmed" :
                which == DOWN_READBACK_DRIFT ? "00010141/00010142 unconfirmed" :
                "00010141/00010140 cleared";
            assert(strstr(messages[checked], expected));
            if (checked) {
                assert(strstr(messages[0], "PMA after clear"));
                assert(post_fail);
                const char *ops[] = { "pmu", "perst", "enable", "gate", "status", "level", "source" };
                char stopped[64];
                snprintf(stopped, sizeof(stopped), "stopped target=%08x sample=%u step=%s ",
                         restore_writes ? 0U : 0x14U, 1 + (post_fail - 1) / POST_COUNT % 2,
                         ops[(post_fail - 1) % POST_COUNT]);
                assert(strstr(messages[0], stopped));
                if (drop_restore) assert(strstr(messages[0], "level=00000014"));
            }
        } else if (down_gate_read()) {
            assert(strstr(messages[0], "clear skipped"));
        }
        if (which == DOWN_PMU)
            assert(strstr(messages[down_gate_read() + checked], "PMU=000000c1/000000c1 errors=0/0"));
        if (which == DOWN_IO) assert(strstr(messages[0], "errors=-5/-5"));
    } else if (which == DOWN_GATE) {
        assert(strstr(messages[0], "PMA shutdown input=00000000 source=00000007"));
        assert(down_writes == 10 && input_writes == 2 && !nak);
    } else if (which == OSC_REOPEN || which == RETRY_REOPEN) {
        assert(strstr(messages[0], "input changed at level shutdown"));
    } else if (which == INPUT_LOST || which == STUCK_INPUT || which == STUCK_SOURCE ||
        which == REOPEN || which == BAD_SOURCE) {
        assert(strstr(messages[0], "input restore unconfirmed"));
        assert(gate == 0x10141 && level == 0x15);
    } else {
        assert(gate == 0x10140 && !level && source == 7 && input == (which == INPUT_BUSY ? 0U : 4U));
    }
    if (success && !pma_trial) {
        assert(input_reads >= 12 && input_writes == 2);
        assert(strstr(info[0], powered ? "PHY powered gate 032c=04/07/04 source=" :
                               reset_trial ? "PHY reset gate 032c=04/07/04 source=" :
                                            "PHY gate 032c=04/07/04 source="));
        assert(strstr(info[0], mode == SHIBA_WLAN_GATE ? "source=07 " : "source=07/03/33/03/07 "));
        assert(strstr(info[1], "PHY input 032c=00000004/00000004/00000004/00000004"));
        assert(strstr(info[2], "Level PLL gate="));
        if (which == INPUT_LOCK) assert(strstr(info[0], "selected=00000001"));
    }
    joint_trial = false;
    gate_trial = source_trial = reset_trial = pma_trial = cal_trial = false;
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
    /* The stock suspend trace retains bit 10 when bypass is cleared. */
    test(BIT10_ON_BYPASS, -EIO, 1, 1, 0);
    test(BIT10_ISOLATED, -EBUSY, 0, 0, 0);
    test(BIT10_ACTIVE, -EBUSY, 0, 0, 0);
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
    for (unsigned i = 0; i < 256; i++) {
        bool valid = i >= 64 && i % 4 == 0;
        u32 word = 0x12340000 | i;
        dbi_test(OK, word, word, valid ? 0 : -EINVAL, valid ? 2 : 1);
    }
    dbi_test(OK, ~0U, 0, -EIO, 1);
    dbi_test(OK, 0x40, ~0U, -EIO, 2);
    dbi_test(OK, 0x40, 0, -EINVAL, 2);
    dbi_test(OK, 0x40, 0x44, -EAGAIN, 2);
    dbi_test(OK, 0x40, 0x140, -EAGAIN, 2);
    dbi_test(BASE_TYPE, 0, 0, -EBUSY, 0);
    dbi_test(BASE_NAK, 0, 0, -EBUSY, 0);
    for (enum fault f = NO_DBI; f <= MAP_DBI; f++)
        dbi_test(f, 0, 0, f == CLAIM_DBI ? -EBUSY : f == MAP_DBI ? -ENOMEM : -ENODEV, 0);
    for (inject = 1; inject <= 3; inject++) {
        dbi_test(DBI_RESET, 0x40, 0x40, -EBUSY, inject - 1);
        dbi_test(DBI_RADIO, 0x40, 0x40, -EBUSY, inject - 1);
    }
    for (inject = 2; inject <= 6; inject++)
        dbi_test(DBI_PMU, 0x40, 0x40, -EIO, (inject - 2) / 2);
    for (inject = 1; inject <= 12; inject++)
        dbi_test(DBI_CLOCK, 0x40, 0x40, inject > 8 ? -EAGAIN : -EBUSY, (inject - 1) / 4);
    dbi_test(CLEAR_ONCE, 0x40, 0x40, -EAGAIN, 2);
    dbi_test(LATE_PIN, 0x40, 0x40, -EBUSY, 2);
    printf("DBI fixed capability read passed 256 pointer values and 37 fault cases.\n");
    eq_test();
    root_port_test();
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
    powered = true;
    input_test(SHIBA_WLAN_SOURCE, INPUT_OK, "LGIABRTCOSZ");
    total = accesses;
    pmu_total = pmu_checks;
    unsigned pin_total = pin_step;
    assert(pin_total >= 4 && !(pin_total % 4));
    for (pin_fail = 1; pin_fail <= pin_total; pin_fail++) input_test(SHIBA_WLAN_SOURCE, INPUT_OK, NULL);
    pin_fail = 0;
    for (inject = 1; inject <= total; inject++) input_test(SHIBA_WLAN_SOURCE, LEVEL_INVALID, NULL);
    for (inject = 1; inject <= pmu_total; inject++) input_test(SHIBA_WLAN_SOURCE, JOINT_PMU, NULL);
    input_test(SHIBA_WLAN_SOURCE, INPUT_LOCK, "LGIABRTCOSZ");
    input_test(SHIBA_WLAN_SOURCE, DROP_SELECT, "LGIABTCOSZ");
    input_test(SHIBA_WLAN_SOURCE, STUCK_SOURCE, "LGIABRR");
    input_test(SHIBA_WLAN_SOURCE, STUCK_INPUT, "LGIABRTCC");
    printf("Powered source passed %u pin, %u MMIO and %u PMU faults.\n", pin_total, total, pmu_total);
    for (int i = 0; i < 2; i++) {
        int mode = i ? SHIBA_WLAN_CAL : SHIBA_WLAN_RESET;
        input_test(mode, INPUT_OK, "LGIABFDFRTCOSZ");
        unsigned io = accesses, pm = pmu_checks, pins = pin_step;
        assert(pins > pin_total && !(pins % 4));
        for (pin_fail = 1; pin_fail <= pins; pin_fail++) input_test(mode, INPUT_OK, NULL);
        pin_fail = 0;
        for (inject = 1; inject <= io; inject++) input_test(mode, LEVEL_INVALID, NULL);
        for (inject = 1; inject <= pm; inject++) input_test(mode, JOINT_PMU, NULL);
        input_test(mode, INPUT_LOCK, "LGIABRTCOSZ");
        input_test(mode, RESET_STUCK, "LGIABFDFFRTCOSZ");
        printf("Powered %s passed %u pin, %u MMIO and %u PMU faults.\n",
               i ? "calibration" : "reset", pins, io, pm);
    }
    input_test(SHIBA_WLAN_CAL, PMA_BUSY, "LGIABFDFRTCOSZ");
    input_test(SHIBA_WLAN_CAL, LATE_PLL_LOSS, "LGIABFDFRTCOSZ");
    input_test(SHIBA_WLAN_CAL, DOWN_PMU, "LGIABFDFRTCOS");
    for (post_fail = 1; post_fail <= 4 * POST_COUNT; post_fail++) {
        post_invalid = false;
        input_test(SHIBA_WLAN_CAL, DOWN_PMU, "LGIABFDFRTCOS");
        post_invalid = true;
        input_test(SHIBA_WLAN_CAL, DOWN_PMU, "LGIABFDFRTCOS");
    }
    post_fail = 0;
    post_invalid = false;
    powered = false;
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
    for (int mode = SHIBA_WLAN_DOWN; mode <= SHIBA_WLAN_CAL; mode++) {
        input_test(mode, INPUT_OK, "LGIABFDFRTCOSZ");
        unsigned io = accesses, pm = pmu_checks;
        for (inject = 1; inject <= io; inject++) input_test(mode, LEVEL_INVALID, NULL);
        for (inject = 1; inject <= pm; inject++) input_test(mode, JOINT_PMU, NULL);
        input_test(mode, PMA_BUSY, "LGIABFDFRTCOSZ");
        input_test(mode, DOWN_BAD, "LGIABFDFRTCOSZ");
        input_test(mode, STALE_LOCK, "LGIABFDFRTCOSZ");
        input_test(mode, STUCK_INPUT, "LGIABFDFRTCC");
        input_test(mode, STUCK_SOURCE, "LGIABFDFRR");
        input_test(mode, DOWN_GATE, "LGIABFDFRTCO");
        for (enum fault f = DOWN_PMU; f < DOWN_END; f++) {
            bool clear = f == DOWN_PMU || f >= DOWN_NO_CLEAR;
            input_test(mode, f, clear ? "LGIABFDFRTCOS" : "LGIABFDFRTCO");
        }
        printf("PMA %s passed %u MMIO and %u PMU faults.\n",
               mode == SHIBA_WLAN_DOWN ? "shutdown" : "calibration", io, pm);
        for (post_fail = 1; post_fail <= 4 * POST_COUNT; post_fail++) {
            post_invalid = false;
            input_test(mode, DOWN_PMU, "LGIABFDFRTCOS");
            post_invalid = true;
            input_test(mode, DOWN_PMU, "LGIABFDFRTCOS");
        }
        drop_restore = true;
        post_fail = 2 * POST_COUNT + POST_LEVEL + 1;
        input_test(mode, DOWN_PMU, "LGIABFDFRTCOS");
        drop_restore = false;
        post_fail = 0;
        for (cleanup = ISOLATION_WRITE; cleanup <= RELEASE_FAILED; cleanup++)
            input_test(mode, DOWN_PMU, "LGIABFDFRTCOS");
        cleanup = CLEAN;
        input_test(mode, DOWN_PMU, "LGIABFDFRTCOS");
        printf("PMA clock cleanup passed %u injected failures, a dropped restore and six late faults.\n",
               8 * POST_COUNT);
    }
    for (cal_fault = PLL_TIMEOUT; cal_fault <= OC_TIMEOUT; cal_fault++)
        input_test(SHIBA_WLAN_CAL, DOWN_PMU, "LGIABFDFRTCOS");
    cal_fault = LATE_PLL_LOSS;
    input_test(SHIBA_WLAN_CAL, DOWN_PMU, "LGIABFDFRTCOS");
    cal_fault = RETRY_NAK;
    input_test(SHIBA_WLAN_CAL, DOWN_PMU, "LGIABFDFRTCO");
    cal_fault = CAL_RADIO;
    input_test(SHIBA_WLAN_CAL, DOWN_PMU, "LGIABFDFRTCO");
    cal_fault = OK;
    printf("PMA calibration preserved four poll timeouts and refused pin and pending-control faults.\n");
    for (unsigned phase = 0; phase < 3; phase++) {
        for (unsigned word = 0; word < 2; word++) {
            settings_drift = phase * 4 + word + 3;
            input_test(SHIBA_WLAN_CAL, SETTINGS_DRIFT, NULL);
            if (phase == 2) input_test(SHIBA_WLAN_CAL, DOWN_PMU, NULL);
        }
    }
    settings_drift = 0;
    printf("PMA settings checked three ordered pairs, six mismatches and both late cleanup paths.\n");
    for (enum shiba_wlan_action m = SHIBA_WLAN_L2; m <= SHIBA_WLAN_EXIT; m++) {
        input_test(m, INPUT_OK, "LGIABFDFRTCOSZ");
        input_test(m, DOWN_PMU, "LGIABFDFRTCOS");
        unsigned start = option_start, end = option_end, first = pmu_start, last = pmu_end;
        assert(end - start == 32 && last - first == 17);
        for (bad_baseline = 1; bad_baseline <= 7; bad_baseline++)
            input_test(m, DOWN_PMU, "LGIABFDFRTCOS");
        bad_baseline = 0;
        for (option_fault = DROP_SET; option_fault <= REVERT_DRIFT; option_fault++)
            input_test(m, DOWN_PMU, "LGIABFDFRTCOS");
        option_fault = BAD_MMIO;
        for (inject = start; inject <= end; inject++) input_test(m, DOWN_PMU, "LGIABFDFRTCOS");
        option_fault = BAD_PMU;
        for (inject = first; inject <= last; inject++) input_test(m, DOWN_PMU, "LGIABFDFRTCOS");
        option_fault = NORMAL;
    }
    printf("PMA cycles checked both settings, both shutdown paths and all in-cycle MMIO and PMU faults.\n");
    for (int down = 0; down <= 1; down++) {
        enum fault f = down ? DOWN_PMU : INPUT_OK;
        input_test(SHIBA_WLAN_GATING, f, down ? "LGIABFDFRTCOS" : "LGIABFDFRTCOSZ");
        for (gating_fault = GATING_INVALID; gating_fault <= GATING_RADIO; gating_fault++) {
            /* Early failures stop before calibration, so there is no PMA shutdown. */
            for (inject = down ? 5 : 1; inject <= 8; inject++) {
                if (gating_fault == GATING_DRIFT && (inject & 1)) continue;
                input_test(SHIBA_WLAN_GATING, f, NULL);
            }
        }
        gating_fault = GATING_OK;
    }
    printf("PMA gating pairs passed four checkpoints and 42 faults across both shutdown paths.\n");
    unsigned port_failures = 0;
    for (unsigned i = 0; i < 2 * ARRAY_SIZE(lane_order); i++) {
        unsigned reg = lane_order[i % ARRAY_SIZE(lane_order)];
        if (reg != 0x710 && reg != 0x80c) continue;
        early_lane_fault = i + 1;
        input_test(SHIBA_WLAN_PORT_CAL, INPUT_OK, NULL);
        port_failures++;
    }
    early_lane_fault = 0;
    for (enum fault f = NO_DBI; f <= MAP_DBI; f++) {
        input_test(SHIBA_WLAN_PORT_CAL, f, NULL);
        port_failures++;
    }
    for (int down = 0; down <= 1; down++) {
        enum fault f = down ? DOWN_PMU : INPUT_OK;
        const char *sequence = down ? "LGIABFDFRTCOS" : "LGIABFDFRTCOSZ";
        eq_fault = EQ_OK;
        for (bad_baseline = 1; bad_baseline <= 6; bad_baseline++) {
            input_test(SHIBA_WLAN_PORT_CAL, f, sequence);
            port_failures++;
        }
        bad_baseline = 0;
        input_test(SHIBA_WLAN_PORT_CAL, f, sequence);
        for (eq_fault = EQ_MMIO; eq_fault <= EQ_RADIO; eq_fault++) {
            for (inject = 1; inject <= (eq_fault >= EQ_PMU ? 29U : 44U); inject++) {
                unsigned offset = (inject - 1) % 19;
                if (eq_fault == EQ_CAP && offset != 6 && offset != 18) continue;
                if (eq_fault == EQ_CHANGE && (inject <= 19 || offset <= 6 || offset >= 18)) continue;
                input_test(SHIBA_WLAN_PORT_CAL, f, sequence);
                port_failures++;
            }
        }
    }
    eq_fault = EQ_OK;
    printf("Calibrated root port tested both shutdown paths and %u faults.\n", port_failures);
    unsigned bridge_failures = 0;
    for (enum fault f = NO_DBI; f <= MAP_EQ; f++) {
        input_test(SHIBA_WLAN_BRIDGE, f, NULL);
        bridge_failures++;
    }
    for (int down = 0; down <= 1; down++) {
        enum fault f = down ? DOWN_PMU : INPUT_OK;
        const char *sequence = down ? "LGIABFDFRTCOS" : "LGIABFDFRTCOSZ";
        input_test(SHIBA_WLAN_BRIDGE, f, sequence);
        for (eq_fault = EQ_PMU; eq_fault <= EQ_RADIO; eq_fault++) {
            for (inject = 1; inject <= 63; inject++) {
                input_test(SHIBA_WLAN_BRIDGE, f, sequence);
                bridge_failures++;
            }
        }
        eq_fault = EQ_OK;
        for (bridge_fault = B_IO; bridge_fault <= B_TYPE; bridge_fault++) {
            for (inject = down ? 61 : 1; inject <= 120; inject++) {
                if (bridge_fault == B_DRIFT && (inject - 1) % 60 < 30) continue;
                if (bridge_fault == B_TYPE && (inject - 1) % 30 != 14) continue;
                input_test(SHIBA_WLAN_BRIDGE, f, sequence);
                bridge_failures++;
            }
        }
        bridge_fault = B_OK;
    }
    printf("Bridge and outbound controls tested both shutdown paths and %u faults.\n", bridge_failures);
    unsigned timing_failures = 0;
    for (int down = 0; down <= 1; down++) {
        enum fault f = down ? DOWN_PMU : INPUT_OK;
        const char *sequence = down ? "LGIABFDFRTCOS" : "LGIABFDFRTCOSZ";
        timing_fault = T_OK;
        input_test(SHIBA_WLAN_PORT_TIMING, f, sequence);
        for (timing_fault = T_IO; timing_fault <= T_CAL; timing_fault++) {
            if (timing_fault == T_IDLE && down) continue; /* No shutdown before calibration. */
            unsigned limit = timing_fault == T_IO ? 268 : timing_fault == T_GPIO ? 356 :
                             timing_fault == T_PMU ? 178 : timing_fault >= T_IDLE ? 11 : 4;
            for (inject = timing_fault == T_STUCK ? 3 : 1; inject <= limit; inject++) {
                input_test(SHIBA_WLAN_PORT_TIMING, f, sequence);
                timing_failures++;
            }
        }
    }
    timing_fault = T_OK;
    printf("Root port timing tested both shutdown paths and %u faults.\n", timing_failures);
    for (enum fault f = NO_DBI; f <= MAP_EQ; f++) input_test(SHIBA_WLAN_CAL_EQ, f, NULL);
    eq_fault = EQ_BASE;
    input_test(SHIBA_WLAN_CAL_EQ, INPUT_OK, NULL);
    for (int down = 0; down <= 1; down++) {
        enum fault f = down ? DOWN_PMU : INPUT_OK;
        const char *sequence = down ? "LGIABFDFRTCOS" : "LGIABFDFRTCOSZ";
        eq_fault = EQ_OK;
        input_test(SHIBA_WLAN_CAL_EQ, f, sequence);
        for (eq_fault = EQ_MMIO; eq_fault <= EQ_RADIO; eq_fault++) {
            unsigned limit = eq_fault == EQ_CHANGE ? 2 : eq_fault >= EQ_PMU ? 18 : 48;
            for (inject = 1; inject <= limit; inject++) {
                unsigned offset = ((inject - 1) % 24) % 9;
                if (eq_fault == EQ_CAP && offset != 6 && offset != 8) continue;
                input_test(SHIBA_WLAN_CAL_EQ, f, sequence);
            }
        }
    }
    eq_fault = EQ_OK;
    printf("PMA Gen3 checked three pairs, both shutdown paths and 195 faults.\n");
    for (int down = 0; down <= 1; down++) {
        enum fault f = down ? DOWN_PMU : INPUT_OK;
        const char *sequence = down ? "LGIABFDFRTCOS" : "LGIABFDFRTCOSZ";
        gen3_fault = GEN3_OK;
        for (bad_baseline = 1; bad_baseline <= 8; bad_baseline++)
            input_test(SHIBA_WLAN_EQ_CYCLE, f, sequence);
        bad_baseline = 0;
        for (gen3_fault = GEN3_OK; gen3_fault < GEN3_MMIO; gen3_fault++)
            input_test(SHIBA_WLAN_EQ_CYCLE, f, sequence);
        for (gen3_fault = GEN3_MMIO; gen3_fault <= GEN3_RADIO; gen3_fault++) {
            unsigned limit = gen3_fault >= GEN3_PMU ? 29 : 72;
            for (inject = 1; inject <= limit; inject++) {
                unsigned offset = ((inject - 1) % 24) % 9;
                if (gen3_fault == GEN3_CAP && offset != 6 && offset != 8) continue;
                input_test(SHIBA_WLAN_EQ_CYCLE, f, sequence);
            }
        }
    }
    gen3_fault = GEN3_OK;
    printf("PMA Gen3 cycle checked both shutdown paths and 372 faults including partial writes.\n");
    unsigned failures = 0, powered_failures = 0;
    for (int down = 0; down <= 1; down++) {
        enum fault f = down ? DOWN_PMU : INPUT_OK;
        const char *sequence = down ? "LGIABFDFRTCOS" : "LGIABFDFRTCOSZ";
        for (int combined = 0; combined <= 2; combined++) {
            powered = combined == 2;
            unsigned before = failures;
            enum shiba_wlan_action action = combined ? SHIBA_WLAN_SEQUENCE : SHIBA_WLAN_L2_HOLD;
            hold_fault = HOLD_OK;
            if (!down) {
                input_test(action, STUCK_INPUT, "LGIABFDFRTCC");
                input_test(action, STUCK_SOURCE, "LGIABFDFRR");
                input_test(action, DROP_CLOSE, "LGIABFDFRTCCOSZ");
                failures += 3;
            }
            input_test(action, f, sequence);
            unsigned limit = hold_reads;
            for (bad_baseline = 1; bad_baseline <= 6; bad_baseline++) {
                input_test(action, f, sequence);
                failures++;
            }
            bad_baseline = 0;
            for (hold_fault = HOLD_DROP; hold_fault <= HOLD_PMU; hold_fault++) {
                unsigned count = hold_fault >= HOLD_MMIO ? limit :
                                 hold_fault == HOLD_PARTIAL ? 2 : combined ? 3 : 1;
                for (inject = 1; inject <= count; inject++) {
                    input_test(action, f, sequence);
                    failures++;
                }
            }
            if (powered) {
                /* A successful PMU read with bit 10 set must also stop the sequence. */
                hold_fault = HOLD_BIT10;
                for (inject = 1; inject <= limit; inject++) {
                    input_test(action, f, sequence);
                    failures++;
                }
                /* Fail PERST, enable direction, enable level and CLKREQ at each read. */
                hold_fault = HOLD_PIN;
                for (inject = 1; inject <= limit * 4; inject++) {
                    input_test(action, f, sequence);
                    failures++;
                }
                powered_failures += failures - before;
            }
            powered = false;
        }
    }
    hold_fault = HOLD_OK;
    printf("PMA hold and sequence checked both shutdown paths and %u faults, %u powered.\n",
           failures, powered_failures);
    for (enum fault f = OTHER_EP; f <= MAP_PCS; f++) input_test(SHIBA_WLAN_CAL, f, "");
    for (enum fault f = PLL_TIMEOUT; f <= DROP_CLEAR_NAK; f++)
        input_test(SHIBA_WLAN_CAL, f, "LGIABFDFRTCOSZ");
    input_test(SHIBA_WLAN_CAL, LATE_PLL_LOSS, "LGIABFDFRTCOSZ");
    input_test(SHIBA_WLAN_CAL, RETRY_NAK, "LGIABFDFRTCOSZ");
    printf("Controller reset passed %u MMIO and %u PMU faults and 18 targeted cases.\n", total, pmu_total);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "trial"
    cc = ["cc", "-Wall", "-Wextra", "-Werror", "-O2"]
    # Exercise the actual DBI comparisons, address writes and reverse unwind.
    stage = [next(line for line in source.splitlines() if line.startswith("#define " + name + "\t"))
             for name in ("SHIBA_APP_LTSSM_ENABLE", "SHIBA_ATU_LAST_CTRL", "SHIBA_ATU_OUTBOUND", "SHIBA_ROOT_MASKS", "SHIBA_EXP_CAP", "SHIBA_PM_CAP")]
    stage += [source[source.index("static const u32 shiba_bridge_offsets"):source.index("struct shiba_route {")],
              source[source.index("static int shiba_bridge_read("):source.index("static int shiba_port_read(")]]
    start = source.index("struct shiba_route {")
    stage += [source[start:source.index("};", start) + 2],
              source[source.index("static bool shiba_bridge_matches"):source.index("static void shiba_windows_report")],
              source[source.index("static const u32 shiba_cfg_idle"):source.index("static const u32 shiba_cfg_live")],
              source[source.index("#define SHIBA_BRIDGE_MEMORY"):source.index("static int shiba_cfg_guard")],
              source[source.index("static int shiba_atu_guard"):source.index("static u32 shiba_cfg_root_link(", source.index("static int shiba_atu_guard"))]]
    (Path(tmp) / "atu-stage.h").write_text("\n".join(stage))
    atu_model = Path(__file__).parent / "wlan-reference/atu-stage-model.c"
    subprocess.run([*cc, "-I", tmp, atu_model, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    fixture = model.replace("PROGRAM_OFFSETS", program) + elbi_read
    driver = trial.replace('#include "shiba-wlan-pma.h"', pma)
    # The separate root scan model exercises the snapshot and PCI lifecycle.
    # The PCI resource model runs the BAR comparison and assignment helper.
    driver = driver[:driver.index("static int shiba_match_bars(")] + driver[driver.index("/* BCM4398 uses"):]
    driver = "#define shiba_root_snapshot(dbi) (assert(0), -EIO)\n" + driver
    driver = "#define shiba_root_capture(dbi, buses) (assert(0), -EIO)\n" + driver
    driver = "#define shiba_ep_snapshot(ctx, rd) ((void)(rd), assert(0), -EIO)\n" + driver
    driver = "#define shiba_scan_locked(regs, claim) ((void)shiba_live_read, assert(0), -EIO)\n" + driver
    call = "sample = shiba_timing_cycle(regs, trace);"
    assert driver.count(call) == 1
    driver = driver.replace(call, "sample = measure_timing(regs, trace);")
    # The write refusal records unexpected writes but ignores the payload.
    refusal = "return PCIBIOS_SET_FAILED;"
    assert driver.count(refusal) == 1
    driver = driver.replace(refusal, "(void)bus; (void)devfn; (void)where; (void)size; (void)value; " + refusal)
    # Exercise every old action in both builds. This mock rejects all
    # masks except bit 0, even when the retention option is compiled in.
    for flags in ([], ["-DCONFIG_SHIBA_WLAN_RETAIN_TEST"]):
        subprocess.run([*cc, *flags, "-x", "c", "-", "-o", exe],
                       input=fixture + driver + cases, text=True, check=True)
        result = subprocess.run([exe], stdout=subprocess.PIPE, text=True, check=True)
        if not flags:
            control = result.stdout
            print(control, end="")
        else:
            assert result.stdout == control
            print("Original PHY cases match with retention support compiled in.")

    # Instrument the boundary to count reads and inject errors. Both
    # builds use the kernel's own transition, guards and cleanup code.
    hook = "ret = shiba_phy_retain(regs);"
    assert driver.count(hook) == 1
    driver = driver.replace(hook, "ret = measure_retain(regs);")
    pair = "shiba_gating_pair(regs, word)"
    assert driver.count(pair) == 1
    driver = driver.replace(pair, "measure_gating(regs, word)")
    release = "ret = shiba_release_cycle(regs, t);"
    assert driver.count(release) == 1
    driver = driver.replace(release, "ret = measure_release(regs, t);")
    trigger = source[source.index("static int shiba_wlan_trigger"):source.index("static int shiba_wlan_perst_set(")]
    for name, text in (("fixture", fixture), ("driver", driver), ("cases", cases), ("trigger", trigger)):
        (Path(tmp) / f"{name}.h").write_text(text)
    # Use this kernel's bus read wrappers and generic reader. Only replace
    # the MMIO loads and the spinlock with checked model operations.
    access = (kernel / "drivers/pci/access.c").read_text()
    wrappers = access[access.index("#define PCI_byte_BAD"):access.index("#ifdef CONFIG_PCI_LOCKLESS_CONFIG")]
    wrappers += access[access.index("#define PCI_OP_READ"):access.index("#define PCI_OP_WRITE")]
    wrappers += access[access.index("PCI_OP_READ(byte,"):access.index("PCI_OP_WRITE(byte,")]
    generic = access[access.index("int pci_generic_config_read("):access.index("EXPORT_SYMBOL_GPL(pci_generic_config_read);")]
    for name, width in (("readb", 1), ("readw", 2), ("readl", 4)):
        assert generic.count(name + "(addr)") == 1
        generic = generic.replace(name + "(addr)", f"pci_sample(bus, addr, {width})")
    ids = (kernel / "include/linux/pci_ids.h").read_text()
    bridge_class = next(l for l in ids.splitlines() if l.startswith("#define PCI_CLASS_BRIDGE_PCI_NORMAL"))
    (Path(tmp) / "pci-access.h").write_text(bridge_class + "\n" + wrappers + generic)
    # Compile the real zero-timeout vendor ID path and the conventional
    # capability walker used before device registration.
    pci = kernel / "drivers/pci"
    private = (pci / "pci.h").read_text()
    probe = (pci / "probe.c").read_text()
    core = (pci / "pci.c").read_text()
    discovery = [
        next(l for l in ids.splitlines() if l.startswith("#define PCI_VENDOR_ID_PCI_SIG")),
        private[private.index("static inline bool pci_bus_rrs_vendor_id("):private.index("static inline void pci_wakeup_event(")],
        probe[probe.index("static bool pci_bus_wait_rrs("):probe.index("EXPORT_SYMBOL(pci_bus_read_dev_vendor_id);")],
        core[core.index("bool pci_device_is_present("):core.index("EXPORT_SYMBOL_GPL(pci_device_is_present);")],
        next(l for l in private.splitlines() if l.startswith("#define PCI_FIND_CAP_TTL")),
        private[private.index("#define PCI_FIND_NEXT_CAP("):private.index("/* Extended Capability finder")],
        core[core.index("static u8 __pci_find_next_cap("):core.index("u8 pci_find_next_capability(")],
        core[core.index("static u8 __pci_bus_find_cap_start("):core.index("/**\n * pci_find_capability -")],
        core[core.index("u8 pci_bus_find_capability("):core.index("EXPORT_SYMBOL(pci_bus_find_capability);")],
        # Match Kbuild for the upstream u32 header vs int capability ID comparison.
        "#pragma GCC diagnostic push",
        '#pragma GCC diagnostic ignored "-Wsign-compare"',
        private[private.index("#define PCI_FIND_NEXT_EXT_CAP("):private.index("/* Functions internal to the PCI core code */")],
        core[core.index("u16 pci_find_next_ext_capability("):core.index("EXPORT_SYMBOL_GPL(pci_find_next_ext_capability);")],
        core[core.index("u16 pci_find_ext_capability("):core.index("EXPORT_SYMBOL_GPL(pci_find_ext_capability);")],
        "#pragma GCC diagnostic pop",
        next(l for l in ids.splitlines() if l.startswith("#define PCI_CLASS_BRIDGE_HOST")),
        access[access.index("int pci_read_config_dword("):access.index("EXPORT_SYMBOL(pci_read_config_dword);")],
        probe[probe.index("static bool pci_ext_cfg_is_aliased("):probe.index("static u32 pci_class(")],
    ]
    (Path(tmp) / "pci-discovery.h").write_text("\n".join(discovery))
    bit10 = Path(__file__).parent / "wlan-reference/bit10-model.c"
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_RETAIN_LINK",
                    "-I", tmp, "-I", kernel / "drivers/soc/samsung", bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    steps = ["-DHOST_RELEASE", "-DHOST_MODE", "-DHOST_EXIT_ONLY", "-DHOST_LINKDOWN",
             "-DHOST_PENDING", "-DHOST_QCH", "-DHOST_MNAK", "-DHOST_LINK_STATE"]
    for length in range(len(steps) + 1):
        flags = steps[:length]
        subprocess.run([*cc, *flags, "-I", tmp, bit10, "-o", exe], check=True)
        subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_WINDOWS",
                    "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_SELECTOR", "-DHOST_ROM", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_SELECTOR", "-DHOST_ROM", "-DHOST_ROM_SIZE", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_SELECTOR", "-DHOST_ROM", "-DHOST_ROM_SIZE", "-DHOST_ROM_ZERO", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_SELECTOR", "-DHOST_EXTCFG", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_EXTCAPS", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_EXTCAPS", "-DHOST_L1SS", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_RCB", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_EP_INTX", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_COMMON_CLOCK", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_COMMON_CLOCK",
                    "-DHOST_RETRAIN", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_PCI_READ", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_PCI_READ", "-DHOST_PCI_EXT", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    for variant in ([], ["-DHOST_VC_SINGLE"]):
        subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                        "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_PCI_READ", "-DHOST_PCI_EXT",
                        "-DHOST_PCI_VC", *variant, "-I", tmp, bit10, "-o", exe], check=True)
        subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_PCI_READ", "-DHOST_ROOT_MSIX",
                    "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_PCIE_CTL", "-DHOST_PCI_READ", "-DHOST_PME",
                    "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_SELECTOR", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_SELECTOR", "-DHOST_PAGE",
                    "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_BARS", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE",
                    "-DHOST_CHIPID", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE",
                    "-DHOST_CHIPID", "-DHOST_EROM", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE",
                    "-DHOST_CHIPID", "-DHOST_EROM", "-DHOST_OOBR", "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE",
                    "-DHOST_CHIPID", "-DHOST_EROM", "-DHOST_OOBR", "-DHOST_COREINFO", "-I", tmp, bit10,
                    "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE",
                    "-DHOST_CHIPID", "-DHOST_EROM", "-DHOST_OOBR", "-DHOST_COREINFO", "-DHOST_EROM1",
                    "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE",
                    "-DHOST_CHIPID", "-DHOST_EROM", "-DHOST_OOBR", "-DHOST_COREINFO", "-DHOST_EROM2",
                    "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE",
                    "-DHOST_CHIPID", "-DHOST_EROM", "-DHOST_OOBR", "-DHOST_COREINFO", "-DHOST_EROM1", "-DHOST_EROM2_CORES",
                    "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
    subprocess.run([*cc, "-DHOST_RELEASE", "-DHOST_TRAIN", "-DHOST_ROUTE", "-DHOST_ID", "-DHOST_HEADER",
                    "-DHOST_INVENTORY", "-DHOST_CAPS", "-DHOST_ASSIGN", "-DHOST_LAYOUT", "-DHOST_DECODE",
                    "-DHOST_CHIPID", "-DHOST_EROM", "-DHOST_OOBR", "-DHOST_OOBR_CORES",
                    "-I", tmp, bit10, "-o", exe], check=True)
    subprocess.run([exe], check=True)
print("WLAN PHY isolation, four fixed PLL registers and 31 refusal or rollback cases passed.")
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
down = "PMA down pll=0 cdr=0 offset=0 down=0a/00/ff/0a lock=0"
cal = "PMA cal pll=1 cdr=10 offset=80 down=0a/03/ff/0a lock=0"
power = [isolated, quiet.replace("reset", "down"), gates, running, reset, down, phy, perst]
locks = [isolated, quiet.replace("reset", "cal"), gates, running, reset, cal, phy, perst]
clocks = ("PMA clocks pmu=000000c1 gate=00010140 status=00000000 "
          "level=00000014/00000000 source=00000007 samples=2+2")
skipped = "PMA down isolation=000000c0 analog=skipped"
cleanup = [isolated, clocks, skipped, perst]
calibrated = "PMA calibration pll=1 cdr=10 offset=80 pending=0"
cal_end = skipped.replace("down", "cal")
cal_cleanup = [isolated, calibrated, clocks, cal_end, perst]
settings = "PMA settings c710=00112233/11223344/22334455 1078=00000000/00000001/00000002 pairs=3"
measured = [isolated, settings, *cal_cleanup[1:]]
baseline = "PMA settings c710=00000c00/00000c00/00000c00 1078=00000000/00000000/00000000 pairs=3"
l2 = "PMA cycle c710=00000f00/00000c00 1078=00000000/00000000 input=07 source=33"
dbi_exit = "PMA cycle c710=00000c00/00000c00 1078=00000001/00000000 input=04 source=07"
gating = "PMA gating c800=00000000/00000421/00000022/00000300 pairs=4"
state = "PHY state 000c=0000000a 0204=00000003 0208=000000ff 0580=0000000a"
extended = state + " 0a80=00000002"
pulse = "WL_REG_ON output=0/1/0 input=0 PERST=0 pmu=000000c0 checks=21"
clkreq = "CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 checks=13 PERST=0 pmu=000000c0"
done = "Powered CLKREQ mux=0/2/0 input=1/0/0/1 fields=5 PERST=0 pmu=000000c0"
powered = [isolated, quiet.replace("reset", "powered"), gates, running, phy, done, perst]
reset_done = done.replace("Powered ", "Powered reset ")
cal_done = done.replace("Powered ", "Powered cal ")
powered_reset = [*powered[:4], reset, phy, reset_done, perst]
powered_cal = [isolated, baseline, *powered[1:4], reset, cal, phy, cal_done, perst]
powered_cleanup = [isolated, baseline, calibrated, clocks, cal_end, cal_done, perst]
valid = (powered, [isolated, clkreq, perst], [isolated, pulse, perst], power, locks, cleanup, cal_cleanup, measured,
         powered_reset, powered_cal, powered_cleanup,
         [isolated, settings, *locks[1:]],
         [isolated], [bypassed], [isolated, perst], [isolated, phy, perst],
         [isolated, pll, phy, perst], [isolated, state, phy, perst],
         [isolated, extended, phy, perst], [isolated, cycle, phy, perst],
         [isolated, level, phy, perst], [isolated, joint, phy, perst],
         [isolated, gates, joint, phy, perst], [isolated, gates[:-1] + "0", joint, phy, perst],
         [isolated, gate_cycle, gates, running, phy, perst],
         [isolated, quiet.replace("reset ", ""), gates, running, phy, perst],
         [isolated, quiet, gates, running, reset, phy, perst],
         [isolated, source_cycle, gates, running, phy, perst])
invalid = ([], [isolated, isolated], [isolated, phy], [isolated, perst, phy],
           [*powered[:5], reset_done, perst], [*powered_reset[:6], done, perst],
           [*powered_reset[:6], cal_done, perst], [*powered_cal[:8], reset_done, perst],
           [*powered_cleanup[:4], cal_done, perst], [*powered_cleanup[:5], reset_done, perst],
           [isolated, settings, *powered_cleanup[2:]], [*powered_cleanup[:5], cal_done.replace("c0", "c1"), perst],
           [isolated, done, perst], [*powered[:5], clkreq, perst], [*powered[:5], perst],
           [isolated, quiet, *powered[2:]], [*powered[:3], joint, *powered[4:]],
           [*powered[:4], done, phy, perst], [*powered[:5], done.replace("c0", "c1"), perst],
           [isolated, powered[1].replace("selected=00000000", "selected=00000001"), *powered[2:]],
           [isolated, clkreq], [isolated, pulse, clkreq, perst], [bypassed, clkreq, perst],
           [isolated, clkreq.replace("0/2/0", "0/2/2"), perst],
           [isolated, clkreq.replace("1/0/0/1", "1/1/1/1"), perst],
           [isolated, clkreq.replace("checks=13", "checks=12"), perst],
           [isolated, clkreq.replace("fields=5", "fields=4"), perst],
           [isolated, clkreq.replace("PERST=0", "PERST=1"), perst],
           [isolated, pulse], [isolated, pulse, pulse, perst], [bypassed, pulse, perst],
           [isolated, pulse.replace("PERST=0", "PERST=1"), perst],
           [isolated, pulse.replace("0/1/0", "0/1/1"), perst],
           [isolated, pulse.replace("c0", "c1"), perst], [isolated, pulse[:-1]+"0", perst],
           measured[:-1], [isolated, settings, perst], [isolated, settings, *cleanup[1:]],
           [isolated, settings, *power[1:]], [isolated, settings, *measured[1:]],
           [isolated, calibrated, settings, clocks, cal_end, perst],
           [isolated, settings[:-1] + "2", *cal_cleanup[1:]],
           [isolated, settings.replace("c710", "c700"), *cal_cleanup[1:]],
           [isolated, settings.replace("1078", "1408"), *cal_cleanup[1:]],
           cleanup[:-1], [isolated, clocks, perst], [isolated, skipped, perst],
           cal_cleanup[:-1], [isolated, clocks, cal_end, perst],
           [isolated, calibrated, clocks, skipped, perst], [isolated, calibrated, cal_end, perst],
           [isolated, clocks, calibrated, cal_end, perst], [isolated, calibrated, clocks, cal, perst],
           [isolated, skipped, clocks, perst], [isolated, clocks, skipped, phy, perst],
           [isolated, clocks, down, perst], [isolated, clocks, cal, perst],
           [isolated, clocks, skipped.replace("c0", "c1"), perst],
           [isolated, clocks, skipped.replace("skipped", "verified"), perst],
           [isolated, clocks, skipped, "PERST input restore failed: -5"],
           power[:5] + locks[5:], locks[:5] + power[5:], locks[:-1], power[:-1],
           locks[:5] + locks[6:], power[:4] + power[5:],
           locks[:5] + [cal.replace("pll=1", "pll=0"), phy, perst],
           locks[:5] + [cal.replace("cdr=10", "cdr=0"), phy, perst],
           locks[:5] + [cal.replace("offset=80", "offset=0"), phy, perst],
           locks[:5] + [cal.replace("lock=0", "lock=1"), phy, perst],
           power[:5] + [down.replace("00/ff", "03/ff"), phy, perst],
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
gen3 = "PMA Gen3 0890=00002001/00000000/81002001 pairs=3 0034=40 checks=12"
eq_cycle = "PMA Gen3 cycle 0890=00002001/00012000/00002001 0034=40 checks=24"
hold = "PMA hold c710=00000f00/00000f00/00000c00 1078=00000000/00000000 input=07/04"
sequence = "PMA sequence c710=00000f00/00000c00 1078=00000001/00000000 0890=00012000/00002001 checks=24"
sequence_done = done.replace("Powered ", "Powered sequence ")
active = "PMU bit 10 active=00000401 samples=2 c800=00000421/00000421 pairs=2 restart required"
retained = [isolated, active, baseline, sequence,
            calibrated, clocks.replace("000000c1", "000004c1"), cal_end.replace("000000c0", "000004c0"),
            done.replace("Powered ", "Powered retain ").replace("000000c0", "000004c0"), perst]
valid += (retained,)
pulse = "PERST levels=0/1/1/0 ltssm=0 checks=10 delay_us=15000-17000"
links = [f"ELBI {phase} 03bc={i:08x} 03a0=00000000 0074=00000001 03a8=00000fff 0474=00000001 samples=2"
         for i, phase in enumerate(("before", "high", "low"), 1)]
released = [isolated, active, pulse, *links, *retained[2:-2],
            retained[-2].replace("retain", "release"), perst]
valid += (released,)
modes = []
for changed, low in ((1, 1), (1, 0), (0x11, 0x11), (0x11, 0)):
    phases = (("before", 0), ("high", 0), ("changed", changed), ("low", low), ("restored", 0))
    words = [f"ELBI {label} 03bc={word:08x} 03a0=00000000 0074=00000000 03a8=00000577 0474=00000000 samples=2"
             for label, word in phases]
    mode = [isolated, active, pulse.replace("checks=10", "checks=14"), *words,
            *retained[2:-2], retained[-2].replace("retain", "mode"), perst]
    modes.append(mode)
    valid += (mode,)
    invalid += ([*mode[:2], pulse, *mode[3:]], [*mode[:-2], released[-2], perst],
                [*mode[:3], *reversed(words), *mode[8:]])
    # Reset can clear the request, but cannot switch between the two readbacks.
    for i, wrong in ((5, 0), (6, changed ^ 0x10), (7, changed)):
        bad = re.sub(r"03bc=[0-9a-f]{8}", f"03bc={wrong:08x}", mode[i])
        invalid += ([*mode[:i], bad, *mode[i+1:]],)
    for i, line in enumerate(words, 3):
        invalid += (mode[:i] + mode[i-1:], mode[:i] + [line.replace("samples=2", "samples=1")] + mode[i+1:])
        for word in re.finditer(r"=([0-9a-f]{8}) ", line):
            bad = line[:word.start(1)] + "00000010" + line[word.end(1):]
            invalid += ([*mode[:i], bad, *mode[i+1:]],)
selectors = []
for reset_mode, reset_sel in ((1, 2), (1, 0), (0, 0)):
    phases = (("before", 0, 0), ("high", 0, 0), ("changed", 1, 0), ("selected", 1, 2),
              ("reset", reset_mode, reset_sel), ("low", reset_mode, 0), ("restored", 0, 0))
    words = [f"ELBI {label} 03bc={m:08x} 03a0={s:08x} 0074=00000000 03a8=00000577 0474=00000000 samples=2"
             for label, m, s in phases]
    selector = [isolated, active, pulse.replace("checks=10", "checks=18"), *words,
                *retained[2:-2], retained[-2].replace("retain", "linkdown"), perst]
    selectors.append(selector)
    valid += (selector,)
    invalid += ([*selector[:2], modes[0][2], *selector[3:]], [*selector[:-2], modes[0][-2], perst],
                [*selector[:3], *reversed(words), *selector[10:]])
    for i, line in enumerate(words, 3):
        for field, value in (("03bc", 0x11), ("03a0", 1), ("0074", 1), ("03a8", 0), ("0474", 1)):
            bad = re.sub(rf"{field}=[0-9a-f]{{8}}", f"{field}={value:08x}", line)
            invalid += ([*selector[:i], bad, *selector[i+1:]],)
        invalid += ([*selector[:i], line.replace("samples=2", "samples=1"), *selector[i+1:]],)
    for i, field, value in ((6, "03a0", 0), (7, "03bc", 1-reset_mode), (8, "03a0", 2),
                            (8, "03bc", 1-reset_mode), (9, "03bc", 1)):
        bad = re.sub(rf"{field}=[0-9a-f]{{8}}", f"{field}={value:08x}", selector[i])
        invalid += ([*selector[:i], bad, *selector[i+1:]],)
transfers = []
for mode_bit, sel, pending in ((1, 2, 1), (1, 2, 0), (1, 0, 0), (0, 0, 0)):
    phases = (("before", 0, 0, 0), ("high", 0, 0, 0), ("changed", 1, 0, 0), ("selected", 1, 2, 0),
              ("pending", 1, 2, 1), ("held", mode_bit, sel, pending), ("reset", mode_bit, sel, 0),
              ("low", mode_bit, 0, 0), ("restored", 0, 0, 0))
    words = [f"ELBI {label} 03bc={m:08x} 03a0={s:08x} 0074={p:08x} 03a8=00000577 0474=00000000 samples=2"
             for label, m, s, p in phases]
    transfer = [isolated, active, pulse.replace("checks=10", "checks=22"), *words,
                *retained[2:-2], retained[-2].replace("retain", "pending"), perst]
    transfers.append(transfer)
    valid += (transfer,)
    invalid += ([*transfer[:2], selectors[0][2], *transfer[3:]],
                [*transfer[:-2], selectors[0][-2], perst], [*transfer[:3], *reversed(words), *transfer[12:]])
    for i, line in enumerate(words, 3):
        _, m, s, p = phases[i-3]
        invalid += (transfer[:i] + transfer[i+1:],
                    [*transfer[:i], line.replace("samples=2", "samples=1"), *transfer[i+1:]])
        for field, value in (("03bc", 1-m), ("03a0", 2-s), ("0074", 1-p), ("03a8", 0), ("0474", 1)):
            if i == 8 and field == "0074" and sel == 2:
                continue  # Reset may clear pending before the first low pair.
            bad = re.sub(rf"{field}=[0-9a-f]{{8}}", f"{field}={value:08x}", line)
            invalid += ([*transfer[:i], bad, *transfer[i+1:]],)
qchannels = []
for transfer in transfers:
    selected = transfer[7].replace("ELBI pending ", "ELBI qch ").replace("03a8=00000577", "03a8=00000000")
    # If Q-channel selection persists across reset, all three earlier words
    # must persist as well. A reset to idle may also clear those requests.
    reset_words = [transfer[8].replace("ELBI held ", "ELBI qreset ")]
    if transfer == transfers[0]:
        reset_words.append(selected.replace("ELBI qch ", "ELBI qreset "))
    for qreset in reset_words:
        qchannel = [*transfer[:2], pulse.replace("checks=10", "checks=26"), *transfer[3:8],
                    selected, qreset, *transfer[8:-2], retained[-2].replace("retain", "qch"), perst]
        qchannels.append(qchannel)
        valid += (qchannel,)
        invalid += ([*qchannel[:2], transfer[2], *qchannel[3:]],
                    [*qchannel[:-2], transfer[-2], perst],
                    [*qchannel[:8], qreset, selected, *qchannel[10:]])
        for i in range(3, 14):
            line = qchannel[i]
            invalid += ([*qchannel[:i], line.replace("samples=2", "samples=1"), *qchannel[i+1:]],)
            for field, mask in (("03bc", 1), ("03a0", 2), ("0074", 1), ("03a8", 0x1000),
                                ("03a8", 0x577), ("0474", 1)):
                if i == 9 and transfer == transfers[0] and field == "03a8" and mask == 0x577:
                    continue  # Both zero and idle are valid here.
                value = int(re.search(rf"{field}=([0-9a-f]{{8}})", line)[1], 16)
                bad = line.replace(f"{field}={value:08x}", f"{field}={value ^ mask:08x}")
                invalid += ([*qchannel[:i], bad, *qchannel[i+1:]],)
master_naks = []
for qchannel in qchannels:
    request = qchannel[8].replace("ELBI qch ", "ELBI mnak ").replace("0474=00000000", "0474=00000001")
    # A retained NAK permits clearing only on the original Q-channel setup.
    reset_words = [qchannel[9].replace("ELBI qreset ", "ELBI mreset ")]
    qch_unchanged = "03a8=00000000" in qchannel[9]
    if qch_unchanged:
        reset_words.append(request.replace("ELBI mnak ", "ELBI mreset "))
    for mreset in reset_words:
        mnak = [*qchannel[:2], pulse.replace("checks=10", "checks=30"), *qchannel[3:9],
                request, mreset, *qchannel[9:-2], retained[-2].replace("retain", "mnak"), perst]
        master_naks.append(mnak)
        valid += (mnak,)
        invalid += ([*mnak[:2], qchannel[2], *mnak[3:]], [*mnak[:-2], qchannel[-2], perst],
                    [*mnak[:9], mreset, request, *mnak[11:]])
        for i in range(3, 16):
            line = mnak[i]
            invalid += ([*mnak[:i], line.replace("samples=2", "samples=1"), *mnak[i+1:]],)
            for field, mask in (("03bc", 1), ("03a0", 2), ("0074", 1), ("03a8", 0x577),
                                ("0474", 1), ("0474", 2)):
                if i == 10 and qch_unchanged and field == "0474" and mask == 1:
                    continue  # PERST can clear just master NAK.
                value = int(re.search(rf"{field}=([0-9a-f]{{8}})", line)[1], 16)
                bad = line.replace(f"{field}={value:08x}", f"{field}={value ^ mask:08x}")
                invalid += ([*mnak[:i], bad, *mnak[i+1:]],)
assert len(master_naks) == 6
state_reports = []
for setup in master_naks:
    report = list(setup)
    for i in range(3, 16):
        report[i] += f" 02e8={i % 4:x} 02c8={i + 32:02x}"
    report[-2] = setup[-2].replace("mnak", "link-state")
    state_reports.append(report)
    valid += (report,)
    invalid += ([*report[:-2], setup[-2], perst], [*setup[:-2], report[-2], perst],
                [*report[:9], report[10], report[9], *report[11:]])
    for i in range(3, 16):
        invalid += ([*report[:i], setup[i], *report[i+1:]],)
        for bad in ("02e8=4 02c8=00", "02e8=1 02c8=40", "02e8=0 02c8=11", "02e8=0 02c8=1",
                    "02e8=0 02c8=01 02e8=0 02c8=01"):
            invalid += ([*report[:i], setup[i] + " " + bad, *report[i+1:]],)
    valid += ([*report[:3], setup[3] + " 02e8=0 02c8=00", *report[4:]],)
train_reports = {"train": [], "train-timeout": []}
training = "LTSSM result=L0 polls=6 last=11 changes=5 path=0001020d110000000000000000000000 stop=2 parked=00"
timeout = "LTSSM result=timeout polls=4800 last=02 changes=1 path=02000000000000000000000000000000 stop=100 parked=00"
for setup in master_naks:
    pulse_train = "PERST levels=0/1/1/0 ltssm=0/1/0 checks=36 delay_us=15000-17000"
    quiet = [line + " 02e8=0 02c8=00" for line in setup[3:16]]
    for key, record in (("train", training), ("train-timeout", timeout)):
        report = [*setup[:2], pulse_train, record, *quiet, *setup[16:-2], setup[-2].replace("mnak", "train"), perst]
        valid += (report,)
        train_reports[key].append(report)
        invalid += ([*report[:2], *report[3:]], [*report[:3], *report[4:]],
                    [*report[:3], record, *report[3:]], [*report[:-2], setup[-2], perst])
        for i in range(4, 17):
            invalid += ([*report[:i], report[i].replace("02c8=00", "02c8=02"), *report[i+1:]],)
parked = [line.replace("stop=2 parked=00", "stop=100 parked=05") if i == 3 else
          line.replace("02c8=00", "02c8=05") if 11 <= i <= 16 else line
          for i, line in enumerate(train_reports["train"][0])]
train_reports["train"].append(parked)
route_reports = []
for original in train_reports["train"]:
    link = "Route link=10130000 buses=00000000 samples=2 wait_ms=100"
    atu = "Route ATU0 ctrl=00000000/00000000 base=60000000/00000000 limit=60001fff target=01000000/00000000"
    routed = [*original[:4], link, atu, *original[4:-2], original[-2].replace("train", "route"), perst]
    route_reports.append(routed)
    valid += (routed,)
    for i, old, new in ((4, "1013", "1014"), (4, "1013", "1023"), (4, "1013", "1813"),
                        (4, "buses=00", "buses=01"), (4, "100", "10"), (4, "samples=2", "samples=1"),
                        (5, "60000000", "ffffffff"), (5, "/00000000 base", "/80000000 base"),
                        (-2, "route", "train")):
        bad = routed.copy()
        bad[i] = bad[i].replace(old, new)
        assert bad != routed
        invalid += (bad,)
window_reports = []
for routed in route_reports:
    windows = [*routed[:6],
               "Route memory=60406000 pref=60516051 upper=00000001/00000002 reset=2 released=2 link=2",
               "Route ATU1 ctrl=00000000/00000000 base=60000000/00000003 limit=601fffff target=20000000/00000004",
               "Route ATU2 ctrl=00000004/00000000 base=60200000/00000005 limit=602fffff target=30000000/00000006",
               *routed[6:-2], routed[-2].replace(" route ", " windows "), perst]
    window_reports.append(windows)
    valid += (windows,)
    for i, old, new in ((6, "reset=2", "reset=1"), (6, "released=2", "released=1"),
                        (6, "link=2", "link=1"), (6, "60516051", "ffffffff"),
                        (7, "ATU1", "ATU0"), (8, "ATU2", "ATU1"), (8, "602fffff", "ffffffff"),
                        (7, "/00000000 base", "/80000000 base"), (8, "/00000000 base", "/00000001 base"),
                        (-2, " windows ", " route ")):
        bad = windows.copy()
        bad[i] = bad[i].replace(old, new)
        assert bad != windows
        invalid += (bad,)
    invalid += ([*windows[:7], windows[8], windows[7], *windows[9:]], [*windows[:7], *windows[6:]],
                [*windows[:6], "CFG0 01:00.0 id=444414e4 reads=1 restored=1", *windows[6:]])
id_reports = []
for routed in route_reports:
    link = "Route link=30110000 buses=00000000 samples=2 wait_ms=100"
    atu = "Route ATU0 ctrl=00000000/00000000 base=00000000/00000000 limit=00000fff target=00000000/00000000"
    device = "CFG0 01:00.0 id=444414e4 reads=1 restored=1"
    found = [*routed[:4], link, atu, device, *routed[6:-2], routed[-2].replace("route", "id"), perst]
    id_reports.append(found)
    valid += (found,)
    for old, new in (("01:00", "02:00"), ("reads=1", "reads=2"), ("restored=1", "restored=0"),
                     ("444414e4", "ffff0001"), ("444414e4", "ffffffff"), ("444414e4", "88880000")):
        invalid += ([*found[:6], device.replace(old, new), *found[7:]],)
    invalid += ([*found[:4], routed[4], *found[5:]], [*found[:5], routed[5], *found[6:]],
                [*found[:6], device, *found[6:]], [*found[:-2], routed[-2], perst])
header_reports = []
for found in id_reports:
    fields = ("CFG0 01:00.0 id=444414e4 cmdstat=00100000 classrev=02800001 "
              "misc=00000000 passes=2 reads=8 restored=1")
    header = [*found[:6], fields, *found[7:-2], found[-2].replace("Powered id ", "Powered header "), perst]
    header_reports.append(header)
    valid += (header,)
    for old, new in (("01:00", "02:00"), ("444414e4", "444514e4"), ("passes=2", "passes=1"),
                     ("reads=8", "reads=7"), ("restored=1", "restored=0"),
                     ("00100000", "00100001"), ("00100000", "00100002"), ("00100000", "00100004"),
                     ("02800001", "02000001"), ("misc=0000", "misc=0001"), ("misc=0000", "misc=0080")):
        invalid += ([*header[:6], fields.replace(old, new), *header[7:]],)
    invalid += ([*found[:7], *header[7:]], [*header[:6], fields, *header[6:]],
                [*header[:-2], found[-2], perst], [*header[:4], route_reports[0][4], *header[5:]])
inventory_reports = []
for header in header_reports:
    fields = header[6].replace("02800001", "02800003").replace("reads=8", "reads=24")
    bars = ("CFG0 bars=12340004/00000001/5678000c/00000002/90000000/00000000 "
            "subsys=aabb14e4 cap=00000040")
    inventory = [*header[:6], fields, bars, *header[7:-2], header[-2].replace(" header ", " inventory "), perst]
    inventory_reports.append(inventory)
    valid += (inventory, [*inventory[:7], bars.replace("cap=00000040", "cap=000000fc"), *inventory[8:]])
    for old, new in (("00100000", "00000000"), ("02800003", "02800004"), ("reads=24", "reads=23"),
                     ("restored=1", "restored=0"), ("misc=00000000", "misc=00000001")):
        invalid += ([*inventory[:6], fields.replace(old, new), *inventory[7:]],)
    for old, new in (("12340004", "ffffffff"), ("aabb14e4", "ffffffff"), ("00000002/", ""),
                     ("cap=00000040", "cap=00000000"), ("cap=00000040", "cap=0000003c"),
                     ("cap=00000040", "cap=00000042"), ("cap=00000040", "cap=00000140")):
        invalid += ([*inventory[:7], bars.replace(old, new), *inventory[8:]],)
    invalid += ([*inventory[:6], *inventory[7:]], [*inventory[:7], *inventory[8:]],
                [*inventory[:6], bars, fields, *inventory[8:]], [*inventory[:7], bars, *inventory[7:]],
                [*inventory[:-2], *header[-2:]], [*header[:-2], *inventory[-2:]])

def capability_report(offsets):
    # Retain the measured inventory. Vary only the conventional list.
    original = inventory_reports[-1]
    fields = original[6].replace("reads=24", f"reads={24 + 2 * len(offsets)}")
    bars = ("CFG0 bars=00000004/00000000/00000004/00000000/0000000c/00000000 "
            "subsys=439814e4 cap=00000048")
    records = [f"CFG0 cap offset={offset:02x} word=0001{following:02x}09"
               for offset, following in zip(offsets, offsets[1:] + [0])]
    return [*original[:6], fields, bars, *records, *original[8:-2],
            original[-2].replace(" inventory ", " caps "), perst]


cap_reports = [capability_report([0x48]), capability_report([0x48, 0xfc, 0x40]),
               capability_report(list(range(0x48, 0x78, 4)))]
valid += tuple(cap_reports)
caps = cap_reports[1]
for index, old, new in ((6, "reads=30", "reads=28"), (6, "reads=30", "reads=31"),
                        (6, "restored=1", "restored=0"), (7, "439814e4", "439714e4"),
                        (7, "00000048", "00000040"), (7, "0000000c", "00000004"),
                        (8, "offset=48", "offset=4c"), (8, "fc09", "fc00"), (8, "fc09", "fcff"),
                        (9, "offset=fc", "offset=f8"), (9, "4009", "0009"), (10, "0009", "4409")):
    bad = caps.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != caps
    invalid += (bad,)
invalid += (capability_report([0x48, 0x3c]), capability_report([0x48, 0x42]),
            capability_report([0x48, 0x48]), capability_report([0x48, 0x80, 0x48]),
            capability_report(list(range(0x48, 0x7c, 4))), [*caps[:9], *caps[8:]],
            [*caps[:8], caps[9], caps[8], *caps[10:]], [*caps[:-2], *inventory_reports[-1][-2:]])
measured = ["CFG0 cap offset=48 word=fe035801", "CFG0 cap offset=58 word=008a6805",
            "CFG0 cap offset=68 word=0038ac09", "CFG0 cap offset=ac word=00020010"]
sized = "CFG0 masks=ffff8004/ffffffff/ffe00004/000000ff/ff00000c/ffffffff reads=37 writes=12 restored=6"
bar_report = [*caps[:6], caps[6].replace("reads=30", "reads=32"), caps[7], *measured, sized,
              *caps[11:-2], caps[-2].replace(" caps ", " bars "), perst]
bar_reports = [bar_report]
rom_word = "CFG0 rom 30=12345800 3c=005a04fe passes=2 reads=7 writes=0 cmd=0"
rom_report = [*bar_report[:12], rom_word, *bar_report[13:-2],
              bar_report[-2].replace(" bars ", " rom "), perst]
rom_zero = rom_report.copy()
rom_zero[12] = rom_word.replace("12345800", "00000000").replace("005a04fe", "00000000")
valid += (rom_report, rom_zero)
for index, old, new in ((8, "fe03", "fe02"), (11, "00020010", "00010010"),
                        (12, "30=", "34="), (12, "3c=", "30="),
                        (12, "12345800", "ffffffff"), (12, "005a04fe", "ffffffff"),
                        (12, "12345800", "1234580"), (12, "005a04fe", "0005a04fe"),
                        (12, "12345800", "12345801"), (12, "12345800", "12345c00"),
                        (12, "005a04fe", "005a05fe"), (12, "005a04fe", "005a10fe"),
                        (12, "passes=2", "passes=1"), (12, "reads=7", "reads=6"),
                        (12, "writes=0", "writes=1"), (12, "cmd=0", "cmd=2"),
                        (-2, " rom ", " caps ")):
    bad = rom_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != rom_report
    invalid += (bad,)
invalid += ([*rom_report[:12], rom_word, *rom_report[12:]],)
measured_rom = "CFG0 rom 30=00000000 3c=00000100 passes=2 reads=7 writes=0 cmd=0"
rom_mask = "CFG0 rom-size 30=00000000 mask=ffff8000 restored=00000000 reads=8 writes=2 cmd=0"
sized_rom = [*rom_report[:12], measured_rom, rom_mask, *rom_report[13:-2],
             rom_report[-2].replace(" rom ", " rom-size "), perst]
sized_zero = sized_rom.copy()
sized_zero[13] = rom_mask.replace("ffff8000", "00000000")
rom_sizes = [sized_rom, sized_zero]
for mask in ("fffff800", "fffff000", "fffc0000", "ffe00000", "80000000"):
    rom_sizes.append([*sized_rom[:13], rom_mask.replace("ffff8000", mask), *sized_rom[14:]])
valid += tuple(rom_sizes)
for index, old, new in ((12, "30=00000000", "30=00000800"), (12, "3c=00000100", "3c=00000000"),
                        (13, "30=00000000", "30=00000800"), (13, "restored=00000000", "restored=00000800"),
                        (13, "reads=8", "reads=7"), (13, "writes=2", "writes=1"), (13, "cmd=0", "cmd=1"),
                        (13, "ffff8000", "ffffffff"), (13, "ffff8000", "ffff8001"),
                        (13, "ffff8000", "fffffc00"), (13, "ffff8000", "ffef0000"),
                        (13, "ffff8000", "ffff800"), (13, "ffff8000", "ffff80000"),
                        (-2, " rom-size ", " rom ")):
    bad = sized_rom.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != sized_rom
    invalid += (bad,)
invalid += ([*sized_rom[:12], *sized_rom[13:]], [*sized_rom[:13], *sized_rom[14:]],
            [*sized_rom[:12], rom_mask, measured_rom, *sized_rom[14:]],
            [*sized_rom[:13], rom_mask, *sized_rom[13:]])
ctl_width = "CFG0 pcie-ctl 06=0010 3d=01 3c=00 passes=2 reads=27 writes=0 cmd=0"
ctl_values = "CFG0 pcie b0=10008001 b4=20e0 b8=00000013 bc=0048 d0=00000800 d4=0400"
ctl_report = [*bar_report[:12], ctl_width, ctl_values, *bar_report[13:-2],
              bar_report[-2].replace(" bars ", " pcie-ctl "), perst]
ctl_zero = ctl_report.copy()
ctl_zero[13] = "CFG0 pcie b0=00000000 b4=0000 b8=00000000 bc=0000 d0=00000000 d4=0000"
valid += (ctl_report, ctl_zero)
for index, old, new in ((10, "0038ac09", "0038ac01"), (12, "06=0010", "06=1000"),
                        (12, "3d=01", "3d=00"), (12, "3c=00", "3c=01"), (12, "passes=2", "passes=1"),
                        (12, "reads=27", "reads=26"), (12, "writes=0", "writes=1"), (12, "cmd=0", "cmd=1"),
                        (13, "bc=", "be="), (13, "d0=", "d4="), (13, "0048", "0x48"),
                        (-2, " pcie-ctl ", " extcfg ")):
    bad = ctl_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != ctl_report
    invalid += (bad,)
for field in ctl_values.split()[2:]:
    for value in ("f" * (len(field) - 3), field[4:], "0" + field[3:]):
        bad = ctl_report.copy()
        bad[13] = bad[13].replace(field, field[:3] + value)
        invalid += (bad,)
invalid += ([*ctl_report[:12], *ctl_report[13:]], [*ctl_report[:13], *ctl_report[14:]],
            [*ctl_report[:12], ctl_values, ctl_width, *ctl_report[14:]],
            [*ctl_report[:13], ctl_values, *ctl_report[13:]])
rcb_values = "CFG0 pcie b0=10008f82 b4=2c10 b8=0046f813 bc=0000 d0=0009081f d4=0000"
rcb_line = "CFG0 RCB bc=10110000/10110000 width=16 writes=1 repeat=59 cmd=0"
rcb_report = [*ctl_report[:13], rcb_values, rcb_line, *ctl_report[14:-2],
              ctl_report[-2].replace(" pcie-ctl ", " rcb "), perst]
rcb_status = rcb_report.copy()
rcb_status[14] = rcb_line.replace("10110000", "34110000")
valid += (rcb_report, rcb_status)
intx_line = "CFG0 INTx 04=0000/0400/0000 06=0010 width=16 reads=13 writes=2 root=0 restored=1"
ep_intx_report = [*rcb_report[:14], intx_line, *rcb_report[15:-2],
                  rcb_report[-2].replace(" rcb ", " ep-intx "), perst]
valid += (ep_intx_report,)
clock_line = "CFG0 clock bc=0000/0040/0040/0000/0000 80=0000/0000/0040/0040/0000 width=16 writes=4 retrain=0 cmd=0"
common_clock_report = [*rcb_report[:14], clock_line, *rcb_report[15:-2],
                       rcb_report[-2].replace(" rcb ", " common-clock "), perst]
valid += (common_clock_report,)
retrain_line = "CFG0 retrain request=0060 polls=2 lt=1 lbms=1 link=70110000 width=16 writes=5 restored=1 cmd=0"
retrain_report = [*rcb_report[:14], retrain_line, *rcb_report[15:-2],
                  rcb_report[-2].replace(" rcb ", " retrain "), perst]
lt_only = retrain_line.replace("lbms=1 link=7011", "lbms=0 link=3011")
lbms_only = retrain_line.replace("polls=2 lt=1", "polls=1 lt=0")
retrain_reports = [[*retrain_report[:14], event, *retrain_report[15:]]
                   for event in (retrain_line, lt_only, lbms_only, lt_only.replace("polls=2", "polls=4800"),
                                 retrain_line.replace("7011", "7013"), lbms_only.replace("7011", "7013"))]
valid += tuple(retrain_reports)
for field, wrong in (("0060", "0040"), ("polls=2", "polls=0"), ("polls=2", "polls=4801"),
                     ("polls=2", "polls=1"), ("polls=2", "polls=02"), ("width=16", "width=32"),
                     ("lbms=1", "lbms=0"), ("7011", "3011"), ("7011", "7811"),
                     ("7011", "7012"), ("7011", "7023"), (retrain_line, lt_only.replace("3011", "3013")),
                     ("writes=5", "writes=4"), ("restored=1", "restored=0"), ("cmd=0", "cmd=2"),
                     (retrain_line, lt_only.replace("lt=1", "lt=0")), (retrain_line, "cfg-retrain"),
                     (retrain_line, clock_line)):
    bad = retrain_report.copy()
    bad[14] = retrain_line.replace(field, wrong)
    assert bad != retrain_report
    invalid += (bad,)
for field, wrong in (("bc=0000", "bc=0040"), ("80=0000", "80=0040"),
                     ("width=16", "width=32"), ("writes=4", "writes=3"),
                     ("retrain=0", "retrain=1"), ("cmd=0", "cmd=2"),
                     (clock_line, "cfg-common-clock")):
    bad = common_clock_report.copy()
    bad[14] = clock_line.replace(field, wrong)
    assert bad != common_clock_report
    invalid += (bad,)
for column in (2, 3):
    for phase in range(5):
        words = clock_line.split()
        name, values = words[column].split("=")
        bits = values.split("/")
        bits[phase] = "0040" if bits[phase] == "0000" else "0000"
        words[column] = name + "=" + "/".join(bits)
        invalid += ([*common_clock_report[:14], " ".join(words), *common_clock_report[15:]],)
for field in rcb_values.split()[2:]:
    bad = common_clock_report.copy()
    bad[13] = rcb_values.replace(field, field[:-1] + "1")
    assert bad != common_clock_report
    invalid += (bad,)
invalid += ([*common_clock_report[:14], clock_line, *common_clock_report[14:]],
            [*common_clock_report[:13], clock_line, rcb_values, *common_clock_report[15:]])
for field, wrong in (("0000/0400", "0400/0400"), ("0400/0000", "0400/0400"),
                     ("0400/", "0000/"), ("06=0010", "06=0000"), ("width=16", "width=32"),
                     ("reads=13", "reads=12"), ("writes=2", "writes=3"), ("root=0", "root=1"),
                     ("restored=1", "restored=0"), (intx_line, "cfg-ep-intx")):
    bad = ep_intx_report.copy()
    bad[14] = intx_line.replace(field, wrong)
    assert bad != ep_intx_report
    invalid += (bad,)
for field in rcb_values.split()[2:]:
    bad = ep_intx_report.copy()
    bad[13] = rcb_values.replace(field, field[:-1] + "1")
    assert bad != ep_intx_report
    invalid += (bad,)
invalid += ([*ep_intx_report[:14], intx_line, *ep_intx_report[14:]],
            [*ep_intx_report[:13], intx_line, rcb_values, *ep_intx_report[15:]])
for old, new in (("bc=", "be="), ("width=16", "width=32"), ("writes=1", "writes=2"),
                 ("repeat=59", "repeat=58"), ("cmd=0", "cmd=1"), ("/1011", "/3011"),
                 ("10110000", "10110008"), ("1011", "1811"), ("1011", "1021"), ("1011", "1012"),
                 (rcb_line, "cfg-rcb")):
    bad = rcb_report.copy()
    bad[14] = rcb_line.replace(old, new)
    invalid += (bad,)
for field in rcb_values.split()[2:]:
    bad = rcb_report.copy()
    bad[13] = rcb_values.replace(field, field[:-1] + "1")
    assert bad != rcb_report
    invalid += (bad,)
invalid += ([*rcb_report[:14], rcb_line, *rcb_report[14:]],
            [*rcb_report[:13], rcb_line, rcb_values, *rcb_report[15:]])
pci_header = "PCI read 00:00.0 id=a5a5144d classrev=00000001 type=01 cap=40 70=00420010 root=53 ep=69 writes=0 cmd=0"
pci_fields = "PCI root 74=04108001 78=2040 7c=00736813 80=0000 94=00000800 98=0400"
pci_class = "PCI class view=06040001 lanes=7 passes=2 3e=0000 raw-after=00000001"
pci_pm = "PCI PMCSR 44=0008/0008 4c=8103/8103 width=16 passes=2 writes=0 cmd=0"
irq_root = "PCI IRQ root 40=5001 50=018a7005 52=018a 70=0010 reads=18 passes=2 writes=0 cmd=0"
irq_ep = "PCI IRQ ep 48=5801 58=008a6805 5a=008a 68=ac09 ac=0010 reads=20 passes=2 writes=0 cmd=0"
pci_core = "PCI core present=1/1 pm=40/48 msi=50/58 pcie=70/ac msix=00/00 reads=22/24 writes=0"
pci_size = "PCI size root100=14820001 ep100=13c10001 bytes=4096/4096 reads=4/3 writes=0"
pci_retry = "PCI retry 8c=0000/0000 8e=0001/0001 cmd=0/0 width=16 reads=8/4 passes=2 writes=0"
pci_report = [*ctl_report[:14], pci_header, pci_fields, pci_class, pci_pm, irq_root, irq_ep, pci_core, pci_size,
              pci_retry, *ctl_report[14:-2],
              ctl_report[-2].replace(" pcie-ctl ", " pci-read "), perst]
pci_zero = pci_report.copy()
pci_zero[15] = "PCI root 74=00000000 78=0000 7c=00000000 80=0000 94=00000000 98=0000"
pci_zero[17] = pci_pm.replace("0008", "0000").replace("8103", "0000")
pci_msix = pci_report.copy()
pci_msix[18] = irq_root.replace("018a7005 52=018a", "80037011 52=8003")
pci_msix[20] = pci_core.replace("msi=50", "msi=00").replace("msix=00", "msix=50")
pci_msix[21] = pci_size.replace("14820001", "00000000")
pci_msix[22] = pci_retry.replace("0000/0000", "0019/0019")
pci_zero[22] = pci_retry.replace("0001/0001", "0000/0000")
invalid += ([*pci_report[:22], *pci_report[23:]], [*pci_report[:22], pci_retry, *pci_report[22:]],
            [*pci_report[:22], "pci-retry", *pci_report[23:]])
for field in pci_retry.split()[2:4]:
    key, pair = field.split("=")
    sample = pair[:4]
    for bad in ("ffff/ffff", "000/000", "00000/00000", "000g/000g", "0010/" + sample, sample + "/0010"):
        invalid += ([*pci_report[:22], pci_retry.replace(field, key + "=" + bad), *pci_report[23:]],)
for old, new in (("cmd=0/0", "cmd=1/0"), ("cmd=0/0", "cmd=0/1"), ("8c=", "8e="),
                 ("8e=", "90="), ("width=16", "width=32"), ("reads=8/4", "reads=4/8"),
                 ("passes=2", "passes=1"), ("writes=0", "writes=1")):
    invalid += ([*pci_report[:22], pci_retry.replace(old, new), *pci_report[23:]],)
invalid += ([*pci_report[:21], *pci_report[22:]], [*pci_report[:21], pci_size, *pci_report[21:]],
            [*pci_report[:21], "pci-size", *pci_report[22:]])
for bad_header in ("a5a5144d", "ffffffff", "1481ffff", "14810000", "14800001", "0fc10001",
                   "10010001", "14910001", "fff10001", "10001", "14810z01"):
    invalid += ([*pci_report[:21], pci_size.replace("14820001", bad_header), *pci_report[22:]],)
invalid += ([*pci_msix[:20], pci_core, *pci_msix[21:]], [*pci_report[:20], pci_msix[20], *pci_report[21:]],
            [*pci_report[:20], *pci_report[21:]], [*pci_report[:20], pci_core, *pci_report[20:]],
            [*pci_report[:20], "pci-core", *pci_report[21:]])
valid += (pci_report, pci_zero, pci_msix)
ep_scan_marker = ("EP scan id=444414e4 class=02800003 cfg=256 reads=125/102 setup=15/18 "
                  "stop=ep/root buses=1/0 hw_writes=0 removed=1")
live_scan_marker = ep_scan_marker.replace("EP scan ", "Live scan ")
ep_scan = [*pci_report, ep_scan_marker]
live_scan = [*pci_report, live_scan_marker]
valid += (ep_scan, live_scan)
invalid += ([*ep_scan, live_scan_marker], [*live_scan, ep_scan_marker])
for action, scan_report in (("ep-scan", ep_scan), ("live-scan", live_scan)):
    marker = scan_report[-1]
    for old, new in (("444414e4", "a5a5144d"), ("02800003", "02800000"), ("cfg=256", "cfg=4096"),
                     ("125/102", "124/102"), ("125/102", "125/101"), ("125/102", "126/102"),
                     ("125/102", "121/103"), ("125/102", "125/103"), ("125/102", "125"), ("125/102", "125/102/1"),
                     ("125/102", "0125/102"), ("125/102", "125/0102"), ("125/102", "125/102x"),
                     ("setup=15/18", "setup=15/17"), ("stop=ep/root", "stop=root/ep"),
                     ("buses=1/0", "buses=0/1"), ("hw_writes=0", "hw_writes=1"),
                     ("removed=1", "removed=0"), (marker, action)):
        invalid += ([*pci_report, marker.replace(old, new)],)
    invalid += ([*scan_report, marker], [*pci_report[:-1], marker, perst],
                [*pci_report[:-2], pci_report[-2].replace(" pci-read ", f" {action} "), perst, marker],
                [*pci_report[:22], pci_retry.replace("writes=0", "writes=1"), *scan_report[23:]])
claim_marker = ("PCI claim window=60000000-605fffff bars=60400000/60000000/60500000 "
                "sizes=00010000/00400000/00100000 decode=0 mmap=0 released=3/1/1")
claim_report = [*live_scan, claim_marker]
valid += (claim_report,)
for old, new in (("window=60000000", "window=60100000"), ("605fffff", "60600000"),
                 ("60400000/60000000", "60000000/60400000"), ("/60500000", "/60600000"),
                 ("00010000", "00020000"), ("00400000", "00200000"), ("00100000", "00080000"),
                 ("decode=0", "decode=1"), ("mmap=0", "mmap=1"), ("3/1/1", "2/1/1"),
                 ("3/1/1", "3/0/1"), ("3/1/1", "3/1/0"), ("3/1/1", "3/1/1 extra"),
                 (claim_marker, "claim")):
    invalid += ([*live_scan, claim_marker.replace(old, new)],)
invalid += ([*claim_report, claim_marker], [*ep_scan, claim_marker], [*pci_report, claim_marker],
            [*pci_report, claim_marker, live_scan_marker], [*pci_report, "live-scan", claim_marker],
            [*pci_report, live_scan_marker.replace("removed=1", "removed=0"), claim_marker])
match_marker = "PCI match bars=60400004/60000004/6050000c writes=3/3 decode=0 restored=1"
match_report = [*claim_report, match_marker]
valid += (match_report,)
for old, new in (("60400004", "60400000"), ("60000004", "6000000c"),
                 ("6050000c", "60500004"), ("3/3", "3/2"), ("3/3", "2/3"),
                 ("decode=0", "decode=1"), ("restored=1", "restored=0"),
                 ("restored=1", "restored=1 extra"), (match_marker, "match")):
    invalid += ([*claim_report, match_marker.replace(old, new)],)
invalid += ([*match_report, match_marker], [*ep_scan, match_marker], [*live_scan, match_marker],
            [*live_scan, match_marker, claim_marker], [*live_scan, "claim", match_marker],
            [*live_scan, claim_marker.replace("3/1/1", "2/1/1"), match_marker])
owned_marker = "PCI owned layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 reads=88 restored=1"
owned_report = [*match_report, owned_marker]
valid += (owned_report,)
for old, new in (("60506000", "60606000"), ("atu1=60000000", "atu1=60100000"),
                 ("605fffff", "60600000"), ("/60000000 ", "/60100000 "),
                 ("0/1/0", "0/1/1"), ("0/1/0", "0/0/0"), ("0/0", "0/2"), ("0/0", "4/0"),
                 ("reads=88", "reads=80"), ("restored=1", "restored=0"),
                 ("restored=1", "restored=1 extra"), (owned_marker, "owned-layout")):
    invalid += ([*match_report, owned_marker.replace(old, new)],)
invalid += ([*owned_report, owned_marker], [*claim_report, owned_marker],
            [*claim_report, owned_marker, match_marker], [*claim_report, "match", owned_marker],
            [*claim_report, match_marker.replace("3/3", "3/2"), owned_marker])
owned_decode_marker = "PCI owned decode ep=0/2/2/2/0 bridge=0/0/2/0/0 width=16 writes=4 restored=1"
owned_decode_tail = [claim_marker.replace("decode=0", "decode=cycle"),
                     match_marker.replace("decode=0", "decode=cycle"),
                     owned_marker.replace("cmd=0/0 reads=88", "cmd=cycle reads=120"),
                     owned_decode_marker]
owned_decode_report = [*live_scan, *owned_decode_tail]
owned_chipid_marker = "PCI owned chipid=60034398 selector=18001000/18000000/18001000 addr=60400000 reads=1 writes=0 unmapped=1"
owned_chipid_report = [*owned_decode_report, owned_chipid_marker]
config_scan_marker = live_scan_marker.replace("hw_writes=0", "hw_writes=32")
config_marker = "PCI live config root=14 ep=18 pmcsr=0008/4108/4008/4108 w1c=0 undo=3 restored=1"
config_report = [*pci_report, config_scan_marker, *owned_decode_tail, owned_chipid_marker, config_marker]
valid += (owned_decode_report, owned_chipid_report, config_report)
invalid += ([*owned_chipid_report, config_marker], [*config_report[:-1], "live-config"],
            [*config_report[:-1]], [*config_report, config_marker],
            [*pci_report, "config-scan", *config_report[-6:]])
for old, new in (("root=14", "root=13"), ("ep=18", "ep=19"),
                 ("0008/", "8008/"), ("4108/", "4008/"), ("/4008/", "/c008/"),
                 ("/4108 ", "/4008 "), ("w1c=0", "w1c=1"),
                 ("undo=3", "undo=2"), ("restored=1", "restored=0")):
    invalid += ([*config_report[:-1], config_marker.replace(old, new)],)
for old, new in (("Live", "EP"), ("125/102", "125/103"), ("15/18", "14/18"),
                 ("hw_writes=32", "hw_writes=31"), ("hw_writes=32", "hw_writes=35"),
                 ("removed=1", "removed=0")):
    invalid += ([*pci_report, config_scan_marker.replace(old, new), *config_report[-6:]],)
invalid += ([*owned_decode_report, "owned-chipid"], [*owned_chipid_report, owned_chipid_marker],
            [*owned_report, owned_chipid_marker], [*live_scan, owned_chipid_marker])
for old, new in (("60034398", "50034398"), ("18001000/", "18004000/"),
                 ("/18000000/", "/18006000/"), ("/18001000 ", "/18000000 "),
                 ("60400000", "60500000"), ("reads=1", "reads=2"),
                 ("writes=0", "writes=1"), ("unmapped=1", "unmapped=0")):
    invalid += ([*owned_decode_report, owned_chipid_marker.replace(old, new)],)
for i, label in enumerate(("cycle-claim", "cycle-match", "cycle-owned", "owned-decode")):
    invalid += ([*live_scan, *owned_decode_tail[:i], label, *owned_decode_tail[i+1:]],
                [*live_scan, *owned_decode_tail[:i+1], *owned_decode_tail[i:]])
for i, old in enumerate((claim_marker, match_marker, owned_marker)):
    invalid += ([*live_scan, *owned_decode_tail[:i], old, *owned_decode_tail[i+1:]],)
for old, new in (("mmap=0", "mmap=1"), ("3/1/1", "2/1/1"), ("3/3", "3/2"),
                 ("enable=0/1/0", "enable=0/1/1"), ("reads=120", "reads=88"),
                 ("0/2/2/2/0", "0/6/2/2/0"), ("0/0/2/0/0", "0/0/6/0/0"),
                 ("0/2/2/2/0", "0/2/2/0/0"), ("0/0/2/0/0", "0/2/2/0/0"),
                 ("width=16", "width=32"), ("writes=4", "writes=3"),
                 ("restored=1", "restored=0"), ("restored=1", "restored=1 extra")):
    for i, record in enumerate(owned_decode_tail):
        if old in record:
            invalid += ([*live_scan, *owned_decode_tail[:i], record.replace(old, new), *owned_decode_tail[i+1:]],)
invalid += ([*owned_report, owned_decode_marker], [*live_scan, *reversed(owned_decode_tail)],
            [*ep_scan, *owned_decode_tail], [*live_scan, *owned_decode_tail[:-1]])
pci_ext = "PCI ext aspm=off l1ss=160/240 rebar=000/220 dlf=170/000 reads=11/21 writes=0"
pci_extended = [*pci_report[:23], pci_ext, *pci_report[23:-2],
                pci_report[-2].replace(" pci-read ", " pci-ext "), perst]
valid += (pci_extended,)
for n, before, after in [(21, "14820001", "00000000"), (23, "aspm=off", "aspm=on"),
                         (23, "160/240", "160/000"), (23, "000/220", "220/220"),
                         (23, "170/000", "000/000"), (23, "11/21", "10/21"),
                         (23, "writes=0", "writes=1"), (23, pci_ext, "pci-extended"),
                         (-2, " pci-ext ", " pci-read ")]:
    bad = pci_extended.copy()
    bad[n] = bad[n].replace(before, after)
    assert bad != pci_extended
    invalid += (bad,)
invalid += ([*pci_extended[:23], pci_ext, *pci_extended[23:]],)

# The low-priority count gates the second port read. Fields past
# the advertised resource count must retain the zero padding.
vc_reports = []
for port, second, count, resources in [
    ("00000000", "00000000", 1, "00000001/00000000/00000000/00000000/00000000"),
    ("00000044", "ff000002", 5, "00000001/00000002/00000003/00000004/ff000005"),
]:
    msg = f"PCI VC 164={port} 168={second} count={count} caps={resources} passes=2 writes=0"
    report = [*pci_extended[:24], msg, *pci_extended[24:-2],
              pci_extended[-2].replace(" pci-ext ", " pci-vc "), perst]
    vc_reports.append(report)
    valid += (report,)
    for malformed in ("pci-virtual", msg.replace("passes=2", "passes=1"), msg.replace("writes=0", "writes=1"),
                      msg.replace(f"count={count}", "count=2"), msg.replace(f"164={port}", "164=ffffffff"),
                      msg.replace(f"168={second}", "168=ffffffff"), msg.replace("caps=00000001", "caps=ffffffff"),
                      msg.replace("caps=00000001/", "caps="), msg.replace(" passes", "/00000000 passes")):
        invalid += ([*report[:24], malformed, *report[25:]],)
    invalid += ([*report[:24], msg, *report[24:]], [*report[:23], *report[24:]],
                [*report[:-2], pci_extended[-2], perst])
for old, new in [("164=00000000", "164=00000010"), ("168=00000000", "168=00000001"),
                 ("/00000000", "/00000001"), ("164=00000000", "164=0000000")]:
    report = vc_reports[0].copy()
    report[24] = report[24].replace(old, new)
    invalid += (report,)
report = vc_reports[1].copy()
report[24] = report[24].replace("164=00000044", "164=00000005").replace("count=5", "count=6")
invalid += (report,)
for index, old, new in ((18, "40=5001", "40=5801"), (18, "50=", "54="), (18, "52=", "50="),
                        (18, "7005", "7105"), (18, "7005", "7001"), (18, "7005", "0005"),
                        (18, "018a", "ffff"), (18, "018a", "008"), (18, "018a", "018A"),
                        (18, "018a7", "018b7"), (18, "52=018a", "52=018b"),
                        (18, "70=0010", "70=7010"), (18, irq_root, "pci-irq-root"),
                        (19, irq_ep, "pci-irq-ep"), (19, "008a", "008b"), (19, "ac09", "0010")):
    bad = pci_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != pci_report
    invalid += (bad,)
for index in (18, 19, 20, 21, 22):
    for field in pci_report[index].split()[2:]:
        bad = pci_report.copy()
        bad[index] = bad[index].replace(field, field + "0")
        invalid += (bad,)
invalid += ([*pci_report[:18], *pci_report[20:]], [*pci_report[:18], irq_ep, irq_root, *pci_report[20:]],
            [*pci_report[:18], irq_root, *pci_report[18:]], [*pci_report[:19], irq_ep, *pci_report[19:]])
pme_pm = pci_pm.replace("8103", "4108")
pme_line = "CFG0 PME 44=0008/0008 4c=4008/4108 width=16 reads=20 writes=2 cmd=0 restored=1"
pme_report = [*pci_report[:17], pme_pm, pme_line, *pci_report[23:-2],
              pci_report[-2].replace(" pci-read ", " pme "), perst]
valid += (pme_report,)
for index, old, new in ((17, "0008", "8008"), (17, "4108", "4008"), (17, "4108", "c108"),
                        (18, "44=", "46="), (18, "4c=", "4e="), (18, "0008", "0000"),
                        (18, "4008", "4108"), (18, "4008", "c008"), (18, "4108", "c108"),
                        (18, "4108", "4008"), (18, "width=16", "width=32"),
                        (18, "reads=20", "reads=19"), (18, "writes=2", "writes=1"),
                        (18, "cmd=0", "cmd=1"), (18, "restored=1", "restored=0"),
                        (18, pme_line, "cfg-pme"), (-2, " pme ", " pci-read ")):
    bad = pme_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != pme_report
    invalid += (bad,)
invalid += ([*pme_report[:18], *pme_report[19:]], [*pme_report[:18], pme_line, *pme_report[18:]],
            [*pme_report[:17], pme_line, pme_pm, *pme_report[19:]])
for old, new in (("44=", "46="), ("4c=", "4e="), ("0008/", "0000/"), ("/8103", "/8003"),
                 ("0008", "ffff"), ("8103", "ffff"), ("0008", "008"), ("8103", "08103"),
                 ("8103", "0x03"), ("0008", "A008"), ("width=16", "width=32"),
                 ("passes=2", "passes=1"), ("writes=0", "writes=1"), ("cmd=0", "cmd=1"),
                 (pci_pm, "pci-pmcsr")):
    bad = pci_report.copy()
    bad[17] = pci_pm.replace(old, new)
    assert bad != pci_report
    invalid += (bad,)
invalid += ([*pci_report[:17], *pci_report[18:]], [*pci_report[:17], pci_pm, *pci_report[17:]],
            [*pci_report[:16], pci_pm, pci_class, *pci_report[18:]])
for index, old, new in ((12, "3d=01", "3d=00"), (13, "bc=", "be="), (14, "00:00.0", "01:00.0"),
                        (14, "144d", "ffff"), (14, "144d", "144c"), (14, "a5a5144d", "a5a5144"),
                        (14, "a5a5", "a5a4"),
                        (14, "classrev=00000001", "classrev=06040001"), (14, "type=01", "type=00"),
                        (14, "cap=40", "cap=70"), (14, "00420010", "00410010"), (14, "root=53", "root=43"),
                        (14, "ep=69", "ep=59"), (14, "writes=0", "writes=1"), (14, "cmd=0", "cmd=1"),
                        (15, "80=0000", "80=0008"), (15, "74=", "78="), (-2, " pci-read ", " pcie-ctl "),
                        (16, "06040001", "00000001"), (16, "06040001", "06040002"),
                        (16, "lanes=7", "lanes=6"), (16, "passes=2", "passes=1"),
                        (16, "3e=0000", "3e=0002"), (16, "raw-after=00000001", "raw-after=06040001")):
    bad = pci_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != pci_report
    invalid += (bad,)
for field in pci_fields.split()[2:]:
    for value in ("f" * (len(field) - 3), field[4:], "0" + field[3:]):
        bad = pci_report.copy()
        bad[15] = bad[15].replace(field, field[:3] + value)
        invalid += (bad,)
invalid += ([*pci_report[:14], *pci_report[15:]], [*pci_report[:15], *pci_report[16:]],
            [*pci_report[:14], pci_fields, pci_header, *pci_report[16:]],
            [*pci_report[:15], pci_fields, *pci_report[15:]],
            [*pci_report[:16], *pci_report[17:]], [*pci_report[:16], pci_class, *pci_report[16:]],
            [*pci_report[:15], pci_class, pci_fields, *pci_report[17:]])
extcfg_word = "CFG0 extcfg 00=444414e4 100=18010001 passes=2 reads=7 writes=0 cmd=0"
extcfg_report = [*bar_report[:12], extcfg_word, *bar_report[13:-2],
                 bar_report[-2].replace(" bars ", " extcfg "), perst]
extcfg_zero = extcfg_report.copy()
extcfg_zero[12] = extcfg_word.replace("18010001", "00000000")
valid += (extcfg_report, extcfg_zero)
for index, old, new in ((8, "fe03", "fe02"), (11, "00020010", "00010010"),
                        (12, "00=4444", "04=4444"), (12, "100=", "104="),
                        (12, "444414e4", "444514e4"), (12, "18010001", "444414e4"),
                        (12, "18010001", "ffffffff"), (12, "18010001", "8010001"),
                        (12, "18010001", "018010001"), (12, "18010001", "1801000g"),
                        (12, "passes=2", "passes=1"), (12, "reads=7", "reads=6"),
                        (12, "writes=0", "writes=1"), (12, "cmd=0", "cmd=2"),
                        (-2, " extcfg ", " rom ")):
    bad = extcfg_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != extcfg_report
    invalid += (bad,)
invalid += ([*extcfg_report[:12], extcfg_word, *extcfg_report[12:]],)


def extcaps_report(rows):
    count = len(rows)
    summary = f"CFG0 extcaps 00=444414e4 count={count} passes=2 reads={5 + 2*count} writes=0 cmd=0"
    return [*bar_report[:12], summary,
            *(f"CFG0 ext offset={pos:03x} word={word:08x}" for pos, word in rows),
            *bar_report[13:-2], bar_report[-2].replace(" bars ", " extcaps "), perst]


ext_first = (0x100, 0x13c10001)
ext_short = extcaps_report([ext_first, (0x13c, 0x00010003)])
ext_list = extcaps_report([ext_first, (0x13c, 0x14810003), (0x148, 0xffc10018), (0xffc, 0x00010000)])
ext_long = extcaps_report([ext_first, *((i, ((i+16) << 20) | 0x10018)
                                      for i in range(0x13c, 0x21c, 16)), (0x21c, 0x00010018)])
valid += (ext_short, ext_list, ext_long)

ep_l1 = extcaps_report([ext_first, (0x13c, 0x15010003), (0x150, 0x16010004),
                        (0x160, 0x1b010002), (0x1b0, 0x22010018), (0x220, 0x24010015),
                        (0x240, 0x3001001e), (0x300, 0x00010019)])
l1_report = [*ep_l1[:21], "DBI extcaps count=4 passes=2 reads=8 writes=0 cmd=0",
             "DBI ext offset=100 word=14820001", "DBI ext offset=148 word=15410003",
             "DBI ext offset=154 word=1641001e", "DBI ext offset=164 word=00010018",
             "L1SS root offset=154 cap=0001081f ctl1=00000000 ctl2=00000008 passes=2",
             "L1SS ep offset=240 cap=0002041e ctl1=00000400 ctl2=00000010 passes=2",
             *ep_l1[21:-2], ep_l1[-2].replace(" extcaps ", " l1ss "), perst]
l1_absent = l1_report.copy()
l1_absent[24] = "DBI ext offset=154 word=16410015"
l1_absent[26] = "L1SS root absent"
valid += (l1_report, l1_absent)
invalid += ([*l1_report[:21], "cfg-l1ss", *l1_report[28:]],
            [*l1_report[:12], "cfg-extcaps", *l1_report[21:]],
            [*l1_report[:26], "L1SS root absent", *l1_report[27:]])
for n in range(21, 28):
    invalid += (l1_report[:n] + l1_report[n+1:],)
for n, before, after in [(19, "3001001e", "30010015"), (21, "reads=8", "reads=7"),
                         (22, "1482", "1481"), (23, "1541", "1501"), (24, "1641", "1601"),
                         (24, "1641", "7001"), (24, "1641", "1643"), (25, "10018", "1001e"),
                         (25, "0001", "1801"), (26, "154", "158"), (27, "240", "244"),
                         (26, "0001081f", "ffffffff"), (27, "00000400", "0000040"),
                         (26, "00000008", "0000000x"), (27, "passes=2", "passes=1")]:
    bad = l1_report.copy()
    bad[n] = bad[n].replace(before, after)
    assert bad != l1_report
    invalid += (bad,)
for index, old, new in ((8, "fe03", "fe02"), (11, "00020010", "00010010"),
                        (12, "444414e4", "444414e5"), (12, "count=4", "count=04"),
                        (12, "passes=2", "passes=1"), (12, "reads=13", "reads=12"),
                        (12, "writes=0", "writes=1"), (12, "cmd=0", "cmd=2"),
                        (13, "13c10001", "13c10002"), (14, "offset=13c", "offset=13d"),
                        (15, "ffc10018", "ffc1001"), (15, "ffc10018", "ffc1001G"),
                        (16, "00010000", "00000000"), (16, "00010000", "0001ffff"),
                        (16, "00010000", "444414e4"), (16, "00010000", "10010018"),
                        (-2, " extcaps ", " extcfg ")):
    bad = ext_list.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != ext_list
    invalid += (bad,)
for offset in (0, 0xfc, 0x100, 0x13c, 0x140, 0x144, 0x149, 0xfff):
    invalid += (extcaps_report([ext_first, (0x13c, (offset << 20) | 0x10003), (offset, 0x00010018)]),)
invalid += (extcaps_report([ext_first, *((i, ((i+16) << 20) | 0x10018)
                                         for i in range(0x13c, 0x22c, 16)), (0x22c, 0x00010018)]),)

selector_word = "CFG0 selector 80=18000000 88=005aa500 passes=2 reads=7 writes=0 cmd=0"
selector_report = [*bar_report[:12], selector_word, *bar_report[13:-2],
                   bar_report[-2].replace(" bars ", " selector "), perst]
selector_zero = selector_report.copy()
selector_zero[12] = selector_word.replace("18000000", "00000000").replace("005aa500", "00000000")
valid += (selector_report, selector_zero)
for index, old, new in ((8, "fe03", "fe02"), (11, "00020010", "00010010"),
                        (12, "80=", "84="), (12, "88=", "80="),
                        (12, "18000000", "ffffffff"), (12, "005aa500", "ffffffff"),
                        (12, "18000000", "1800000"), (12, "005aa500", "0005aa500"),
                        (12, "passes=2", "passes=1"), (12, "reads=7", "reads=6"),
                        (12, "writes=0", "writes=1"), (12, "cmd=0", "cmd=2"),
                        (-2, " selector ", " caps ")):
    bad = selector_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != selector_report
    invalid += (bad,)
invalid += ([*selector_report[:12], selector_word, *selector_report[12:]],)
page_before = "CFG0 selector 80=18001000 88=00080080 passes=2 reads=7 writes=0 cmd=0"
page_cycle = "CFG0 page 80=18001000/18000000/18001000 88=00080080 reads=14 writes=2 cmd=0 restored=1"
page_report = [*selector_report[:12], page_before, page_cycle, *selector_report[13:-2],
               selector_report[-2].replace(" selector ", " page "), perst]
valid += (page_report,)
for index, old, new in ((8, "fe03", "fe02"), (12, "18001000", "18000000"),
                        (12, "00080080", "00080081"), (13, "80=18001000", "80=18002000"),
                        (13, "/18000000/", "/18001000/"), (13, "/18001000 ", "/18000000 "),
                        (13, "00080080", "00000000"), (13, "reads=14", "reads=13"),
                        (13, "writes=2", "writes=3"), (13, "cmd=0", "cmd=2"),
                        (13, "restored=1", "restored=0"), (-2, " page ", " selector ")):
    bad = page_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != page_report
    invalid += (bad,)
invalid += ([*page_report[:12], page_cycle, page_before, *page_report[14:]],
            [*page_report[:13], page_cycle, *page_report[13:]])
valid += (bar_report,)
for index, old, new in ((8, "fe03", "fe02"), (11, "00020010", "00010010"),
                        (12, "ffff8004", "ffffffff"), (12, "ffff8004", "00000004"),
                        (12, "ffff8004", "fff78004"), (12, "ffe00004", "ffe0000c"),
                        (12, "000000ff", "00000000"), (12, "000000ff", "0000feff"),
                        (12, "ff00000c", "ff000004"), (12, "ff00000c/", ""),
                        (12, "reads=37", "reads=36"), (12, "writes=12", "writes=11"),
                        (12, "restored=6", "restored=5"), (-2, " bars ", " caps ")):
    bad = bar_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != bar_report
    invalid += (bad,)
invalid += ([*bar_report[:12], *bar_report[13:]], [*bar_report[:13], *bar_report[12:]])
assigned = "CFG0 assigned=60400004/60000004/6050000c upper=0 reads=80 writes=6 restored=6"
assign_report = [*bar_report[:12], assigned, *bar_report[13:-2],
                 bar_report[-2].replace(" bars ", " assign "), perst]
valid += (assign_report,)
for index, old, new in ((8, "fe03", "fe02"), (12, "60400004", "60410004"),
                        (12, "60000004", "60000000"), (12, "6050000c", "60500004"),
                        (12, "upper=0", "upper=1"), (12, "reads=80", "reads=79"),
                        (12, "writes=6", "writes=5"), (12, "restored=6", "restored=5"),
                        (-2, " assign ", " bars ")):
    bad = assign_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != assign_report
    invalid += (bad,)
invalid += ([*assign_report[:12], *assign_report[13:]], [*assign_report[:13], *assign_report[12:]])
layout = "CFG0 layout=60506000 atu1=60000000/605fffff/60000000 enable=0/1/0 cmd=0/0 restored=1"
layout_report = [*assign_report[:12], assigned.replace("reads=80", "reads=88"), layout,
                 *assign_report[13:-2], assign_report[-2].replace(" assign ", " layout "), perst]
valid += (layout_report,)
for index, old, new in ((8, "fe03", "fe02"), (12, "reads=88", "reads=80"),
                        (12, "60400004", "60410004"), (13, "60506000", "00000000"),
                        (13, "atu1=60000000", "atu1=60100000"), (13, "605fffff", "606fffff"),
                        (13, "ffff/60000000", "ffff/60000010"), (13, "0/1/0", "0/1/1"),
                        (13, "cmd=0/0", "cmd=0/2"), (13, "cmd=0/0", "cmd=4/0"),
                        (13, "restored=1", "restored=0"), (-2, " layout ", " assign ")):
    bad = layout_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != layout_report
    invalid += (bad,)
invalid += ([*layout_report[:12], layout, layout_report[12], *layout_report[14:]],
            [*layout_report[:13], *layout_report[14:]])
decoded = "CFG0 decode ep=0/2/2/2/0 bridge=0/0/2/0/0 width=16 writes=4 restored=1"
decode_report = [*layout_report[:12], assigned.replace("reads=80", "reads=120"), layout, decoded,
                 *layout_report[14:-2], layout_report[-2].replace(" layout ", " decode "), perst]
valid += (decode_report,)
for index, old, new in ((8, "fe03", "fe02"), (12, "reads=120", "reads=88"),
                        (13, "enable=0/1/0", "enable=0/1/1"), (13, "cmd=0/0", "cmd=0/2"),
                        (14, "ep=0/2/2/2/0", "ep=0/2/6/2/0"), (14, "2/2/2/0", "2/2/2/2"),
                        (14, "0/0/2/0/0", "0/2/2/0/0"), (14, "0/0/2/0/0", "0/0/2/2/2"),
                        (14, "width=16", "width=32"), (14, "writes=4", "writes=3"),
                        (14, "restored=1", "restored=0"), (-2, " decode ", " layout ")):
    bad = decode_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != decode_report
    invalid += (bad,)
invalid += ([*decode_report[:13], decoded, layout, *decode_report[15:]],
            [*decode_report[:14], *decode_report[15:]])
chipid = "BAR0 chipid=1ab34398 addr=60400000 reads=1 writes=0 cfg_checks=14"
chipid_report = [*page_report[:14], *decode_report[12:15], chipid, *decode_report[15:-2],
                 decode_report[-2].replace(" decode ", " chipid "), perst]
valid += (chipid_report,)
for index, old, new in ((12, "18001000", "18002000"), (13, "18000000", "18001000"),
                        (14, "60400004", "60410004"), (15, "0/1/0", "0/1/1"),
                        (16, "0/2/2/2/0", "0/2/6/2/0"), (17, "1ab34398", "ffffffff"),
                        (17, "1ab", "1ag"), (17, "1ab", "ab"), (17, "34398", "44398"),
                        (17, "34398", "34399"), (17, "60400000", "60400004"),
                        (17, "reads=1", "reads=2"), (17, "writes=0", "writes=1"),
                        (17, "cfg_checks=14", "cfg_checks=13"), (-2, "chipid", "decode")):
    bad = chipid_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != chipid_report
    invalid += (bad,)
for index in range(12, 18):
    invalid += ([*chipid_report[:index], *chipid_report[index+1:]],
                [*chipid_report[:index], *chipid_report[index-1:]])
erom = "BAR0 erom2=18101078 addr=604000fc reads=2 writes=0 cfg_checks=6 stable=1"
erom_report = [*chipid_report[:17], chipid.replace("1ab34398", "60034398"), erom,
               *chipid_report[18:-2], chipid_report[-2].replace(" chipid ", " erom "), perst]
# Exercise the Pixel value and both ends of the accepted address range
# independently of the pointer chosen by the simulated endpoint.
erom_reports = [erom_report]
for ptr in ("18007118", "18002008", "18fffff8"):
    erom_reports.append([*erom_report[:18], erom.replace("18101078", ptr), *erom_report[19:]])
valid += tuple(erom_reports)
for index, old, new in ((17, "60034398", "10034398"), (17, "60034398", "60134398"),
                        (18, "18101078", "18000008"), (18, "18101078", "18001008"),
                        (18, "18101078", "19000008"), (18, "18101078", "18101000"),
                        (18, "18101078", "18101004"), (18, "18101078", "1810107"),
                        (18, "18101078", "181010780"), (18, "18101078", "18101z78"),
                        (18, "604000fc", "604000f8"), (18, "reads=2", "reads=1"),
                        (18, "writes=0", "writes=1"), (18, "stable=1", "stable=0"),
                        (18, "cfg_checks=6", "cfg_checks=5"), (-2, "erom", "chipid")):
    bad = erom_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != erom_report
    invalid += (bad,)
invalid += ([*erom_report[:18], *erom_report[19:]],
            [*erom_report[:18], *erom_report[17:]],
            [*erom_report[:17], erom, erom_report[17], *erom_report[19:]])
router_page = "CFG0 router 80=18001000/18006000/18001000 reads=30 writes=2 layout=2 restored=1"
router_reports = []
for cap in (0x00200013, 1, 0x8000001f):
    count = cap & 31
    router = (f"BAR0 oobr={cap:08x} cores={count} total={35+count} "
              "reads=2 writes=0 cfg_checks=9 stable=1")
    router_reports.append([*erom_report[:18], erom.replace("18101078", "18007118"),
                           router_page, router, *erom_report[19:-2],
                           erom_report[-2].replace(" erom ", " oobr "), perst])
valid += tuple(router_reports)
router_report = router_reports[0]
for index, old, new in ((17, "60034398", "60134398"), (18, "18007118", "18007120"),
                        (19, "18006000", "18007000"), (19, "reads=30", "reads=29"),
                        (19, "layout=2", "layout=1"), (19, "restored=1", "restored=0"),
                        (20, "00200013", "00200003"), (20, "00200013", "00200z13"),
                        (20, "cores=19", "cores=019"), (20, "total=54", "total=53"),
                        (20, "00200013 cores=19 total=54", "ffffffff cores=31 total=66"),
                        (20, "00200013 cores=19 total=54", "00200000 cores=0 total=35"),
                        (20, "reads=2", "reads=1"), (20, "writes=0", "writes=1"),
                        (20, "cfg_checks=9", "cfg_checks=8"), (20, "stable=1", "stable=0"),
                        (-2, "oobr", "erom")):
    bad = router_report.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != router_report
    invalid += (bad,)
invalid += ([*router_report[:19], router_report[20], router_page, *router_report[21:]],
            [*router_report[:21], *router_report[20:]])
erom1_page = "CFG0 erom1 80=18001000/18007000/18001000 reads=30 writes=2 layout=3 restored=1"
observed_cap = "BAR0 oobr=17b5214b cores=11 total=46 reads=2 writes=0 cfg_checks=9 stable=1"
def first_pair(core, iface):
    raw = core & 0xfff
    core_id = raw | 0x800 if raw < 0xff else raw
    return (f"BAR0 coreinfo={core:08x} iface={iface:08x} id={core_id:03x} "
            f"rev={core >> 12 & 255} interfaces={iface >> 12 & 15} reads=4 writes=0 cfg_checks=15 stable=1")
def core_report(core, iface):
    return [*router_report[:20], observed_cap, erom1_page, first_pair(core, iface),
            *router_report[21:-2], router_report[-2].replace(" oobr ", " coreinfo "), perst]
core_reports = [core_report(0x013a5017, 0x3008), core_report(0, 0xf004),
                core_report(0x000ff0fe, 0), core_report(0x123000ff, 1), core_report(0xabcdefff, 0x12345678)]
valid += tuple(core_reports)
pair = core_reports[0]
for index, old, new in ((20, "17b5214b", "17b5216b"), (21, "18007000", "18006000"),
                        (21, "layout=3", "layout=2"), (21, "restored=1", "restored=0"),
                        (22, "013a5017", "013a501g"), (22, "00003008", "0003008"),
                        (22, "id=817", "id=017"), (22, "rev=165", "rev=164"),
                        (22, "interfaces=3", "interfaces=2"), (22, "reads=4", "reads=2"),
                        (22, "writes=0", "writes=1"), (22, "cfg_checks=15", "cfg_checks=14"),
                        (22, "stable=1", "stable=0"), (-2, "coreinfo", "oobr")):
    bad = pair.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != pair
    invalid += (bad,)
invalid += (core_report(0, 0), core_report(0xffffffff, 1), core_report(1, 0xffffffff),
            [*pair[:21], pair[22], erom1_page, *pair[23:]], [*pair[:23], *pair[22:]])
dap = core_report(0x65, 0x227c)
def table_entry(i, core, iface):
    return first_pair(core, iface).split(" reads=")[0] + f" offset={8*i:03x}"
rows = [table_entry(i, 0x21000+i, 0x4000+8*i) for i in range(1, 35)]
summary = "BAR0 erom1 entries=35 last=114 reads=140 writes=0 cfg_checks=423 stable=1"
table = [*dap[:23], *rows, summary, *dap[23:-2], dap[-2].replace(" coreinfo ", " erom1 "), perst]
valid += (table,)
for index, old, new in ((23, "offset=008", "offset=000"), (56, "offset=110", "offset=118"),
                        (23, "id=801", "id=001"), (42, "rev=33", "rev=32"),
                        (56, "interfaces=4", "interfaces=5"), (57, "entries=35", "entries=34"),
                        (57, "last=114", "last=118"), (57, "reads=140", "reads=139"),
                        (57, "writes=0", "writes=1"), (57, "cfg_checks=423", "cfg_checks=422"),
                        (57, "stable=1", "stable=0"), (-2, "erom1", "coreinfo")):
    bad = table.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != table
    invalid += (bad,)
for first in (first_pair(0x66, 0x227c), first_pair(0x65, 0x227d)):
    invalid += ([*table[:22], first, *table[23:]],)
for core, iface in ((0, 0), (0xffffffff, 1), (1, 0xffffffff)):
    invalid += ([*table[:56], table_entry(34, core, iface), *table[57:]],)
invalid += ([*table[:23], *reversed(rows), *table[57:]], [*table[:39], *table[38:]],
            [*table[:57], table_entry(35, 1, 1), *table[57:]])
def router_entry(i, core, iface):
    return first_pair(core, iface).split(" reads=")[0] + f" router={0x140+0x80*i:03x}"
router_rows = [router_entry(i, 0x11000+i, 0x3000+8*i) for i in range(11)]
router_totals = "BAR0 router entries=11 last=644 reads=44 writes=0 cfg_checks=132 stable=1"
router_cores = [*router_report[:20], observed_cap, *router_rows, router_totals,
                *router_report[21:-2], router_report[-2].replace(" oobr ", " oobr-cores "), perst]
valid += (router_cores,)
for index, old, new in ((20, "17b5214b", "17b5216b"), (21, "router=140", "router=148"),
                        (31, "router=640", "router=644"), (25, "id=804", "id=004"),
                        (23, "rev=17", "rev=18"), (27, "interfaces=3", "interfaces=4"),
                        (31, "router=", "offset="), (32, "entries=11", "entries=10"),
                        (32, "last=644", "last=640"), (32, "reads=44", "reads=46"),
                        (32, "writes=0", "writes=1"), (32, "cfg_checks=132", "cfg_checks=141"),
                        (32, "stable=1", "stable=0"), (-2, "oobr-cores", "oobr")):
    bad = router_cores.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != router_cores
    invalid += (bad,)
for core, iface in ((0, 0), (0xffffffff, 1), (1, 0xffffffff)):
    invalid += ([*router_cores[:31], router_entry(10, core, iface), *router_cores[32:]],)
invalid += ([*router_cores[:21], *reversed(router_rows), *router_cores[32:]],
            [*router_cores[:32], router_entry(11, 1, 1), *router_cores[32:]])
iface_rows = [f"BAR0 iface-data {0x118 + 4*i:03x}=" +
              "/".join(f"{word:08x}" for word in range(i, min(89, i+4))) for i in range(0, 89, 4)]
iface_totals = "BAR0 interfaces words=89 last=278 reads=178 writes=0 cfg_checks=534 stable=1"
interfaces = [*dap[:23], *iface_rows, iface_totals, *dap[23:-2],
              dap[-2].replace(" coreinfo ", " erom2 "), perst]
valid += (interfaces,)
core_words = [*range(110), 0x08000110, 0x18081004]
core_iface_rows = [f"BAR0 iface-data {0x27c + 4*i:03x}=" +
                   "/".join(f"{word:08x}" for word in core_words[i:i+4]) for i in range(0, 112, 4)]
core_iface_totals = "BAR0 interfaces words=112 last=438 reads=224 writes=0 cfg_checks=672 stable=1"
core_interfaces = [*table[:56], table_entry(34, 0x1820043b, 0x1430), summary, *core_iface_rows,
                   core_iface_totals, *table[58:-2], table[-2].replace(" erom1 ", " erom2-cores "), perst]
core_distance = core_interfaces.copy()
core_distance[85] = core_distance[85].replace("08000110", "28000110")
valid += (core_interfaces, core_distance)
for index, old, new in ((58, "27c=", "278="), (58, "00000000", "ffffffff"), (59, "00000004/", ""),
                        (60, "00000008", "0000000g"), (85, "42c=", "430="), (85, "0000006c", "ffffffff"),
                        (85, "08000110", "08000108"), (85, "08000110", "18000110"),
                        (85, "/18081004", ""), (85, "18081004", "ffffffff"),
                        (86, "words=112", "words=109"), (86, "last=438", "last=43c"),
                        (86, "reads=224", "reads=225"), (86, "writes=0", "writes=1"),
                        (86, "cfg_checks=672", "cfg_checks=673"), (86, "stable=1", "stable=0"),
                        (-2, "erom2-cores", "erom2")):
    bad = core_interfaces.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != core_interfaces
    invalid += (bad,)
for core, iface in ((0x1820043a, 0x1430), (0x1820043b, 0x1434)):
    invalid += ([*core_interfaces[:56], table_entry(34, core, iface), *core_interfaces[57:]],)
invalid += ([*core_interfaces[:58], *reversed(core_iface_rows), *core_interfaces[86:]],
            [*core_interfaces[:58], *interfaces[23:47], *core_interfaces[87:]],
            [*interfaces[:23], *core_interfaces[58:87], *interfaces[47:]])
limit_report = interfaces.copy()
limit_report[27:30] = [
    "BAR0 iface-data 158=00000010/00000011/00000012/610001c0",
    "BAR0 iface-data 168=08000013/00000020/80000000/ffffffff",
    "BAR0 iface-data 178=ffffffff/00000019/0000001a/0000001b",
]
valid += (limit_report,)
for i, word in ((27, "610001c0"), (28, "08000013"), (28, "00000020"),
                (28, "80000000"), (28, "ffffffff")):
    bad = limit_report.copy()
    bad[i] = bad[i].replace(word, word[:-1] + "1")
    assert bad != limit_report
    invalid += (bad,)
for index, old, new in ((23, "118=", "11c="), (23, "00000000", "ffffffff"), (31, "00000020", "0000002g"),
                        (24, "00000004/", ""), (25, "00000008", "000000008"),
                        (45, "278=", "27c="), (45, "00000058", "00000058/00000059"),
                        (45, "00000058", "ffffffff"), (46, "words=89", "words=88"),
                        (46, "last=278", "last=27c"), (46, "reads=178", "reads=179"),
                        (46, "writes=0", "writes=1"), (46, "cfg_checks=534", "cfg_checks=535"),
                        (46, "stable=1", "stable=0"), (-2, "erom2", "erom1")):
    bad = interfaces.copy()
    bad[index] = bad[index].replace(old, new)
    assert bad != interfaces
    invalid += (bad,)
for first in (first_pair(0x66, 0x227c), first_pair(0x65, 0x227d)):
    invalid += ([*interfaces[:22], first, *interfaces[23:]],)
invalid += ([*interfaces[:23], *reversed(iface_rows), *interfaces[46:]],
            [*interfaces[:46], iface_rows[-1], *interfaces[46:]])
valid += (parked,)
for i in range(4, 17):
    bad = parked[i][:-2] + ("05" if i < 11 else "00")
    invalid += ([*parked[:i], bad, *parked[i+1:]],)
for record in (parked[3].replace("stop=100", "stop=99"), timeout.replace("parked=00", "parked=05")):
    invalid += ([*parked[:3], record, *parked[4:]],)
for old, new in (("result=L0", "result=timeout"), ("polls=6", "polls=4801"), ("polls=6", "polls=4"),
                 ("changes=5", "changes=4"), ("stop=2", "stop=1"), ("stop=2", "stop=101"),
                 ("last=11", "last=10"), ("0102", "1102"), ("0102", "0101"), ("0102", "0140"),
                 ("0d11", "0d0e"), ("0d1100", "0d1101"), ("path=", "path=0")):
    report = train_reports["train"][0]
    invalid += ([*report[:3], training.replace(old, new), *report[4:]],)
for field, bad in (("0/1/1/0", "0/1/1/1"), ("ltssm=0", "ltssm=1"),
                   ("checks=10", "checks=9"), ("15000", "5000")):
    invalid += ([isolated, active, pulse.replace(field, bad), *released[3:]],)
invalid += ([isolated, active, pulse, *retained[2:]], [isolated, active, pulse, *released[2:]],
            [*released[:3], *reversed(links), *released[6:]])
for i, line in enumerate(links, 3):
    invalid += (released[:i] + released[i+1:], released[:i] + released[i-1:])
    for wrong in (line.replace("samples=2", "samples=1"), line.replace("03bc", "03c0"),
                  line.replace(line.split()[1], "unknown")):
        invalid += ([*released[:i], wrong, *released[i+1:]],)
    for word in re.finditer(r"=([0-9a-f]{8}) ", line):
        bad = line[:word.start(1)] + "ffffffff" + line[word.end(1):]
        invalid += ([*released[:i], bad, *released[i+1:]],)
for bad in ("00000420/00000421", "00000421/00000420", "ffffffff/00000421",
            "00000421/ffffffff", "00000421", "00000421/00000421/00000421"):
    invalid += ([isolated, active.replace("00000421/00000421", bad), *retained[2:]],)
for bad in (active.replace("pairs=2", "pairs=1"), active.replace("c800", "c804"),
            active.replace(" c800=00000421/00000421 pairs=2", "")):
    invalid += ([isolated, bad, *retained[2:]],)
for i in range(1, len(retained)):
    invalid += (retained[:i] + retained[i+1:], retained[:i] + retained[i-1:])
for i in (1, 5, 6, 7):
    for word in ("000000", "000006"):
        changed = retained.copy()
        changed[i] = changed[i].replace("000004", word)
        invalid += (changed,)
powered_sequences = []
for report_lines in (powered_cal, powered_cleanup):
    tail = [*report_lines[2:-2], sequence_done, perst]
    complete = [isolated, baseline, sequence, *tail]
    powered_sequences.append(complete)
    valid += (complete,)
    for wrong in (hold, eq_cycle, sequence.replace("checks=24", "checks=23"),
                  sequence.replace("00002001", "00012000")):
        invalid += ([isolated, baseline, wrong, *tail],)
    invalid += ([isolated, settings, sequence, *tail], [isolated, baseline, *tail],
                [*complete[:-2], cal_done, perst])
for tail in (locks[1:], cal_cleanup[1:]):
    for line in (hold, sequence):
        valid += ([isolated, baseline, line, *tail],)
        invalid += ([isolated, settings, line, *tail], [isolated, line, *tail],
                    [isolated, baseline, line, *tail[:-1]], [isolated, baseline, line, eq_cycle, *tail],
                    [isolated, baseline, hold, line, *tail], [bypassed, baseline, line, *tail])
        for word in re.finditer(r"[=/]([0-9a-f]+)", line):
            bad = line[:word.start(1)] + "f" * len(word[1]) + line[word.end(1):]
            invalid += ([isolated, baseline, bad, *tail],)
    valid += ([isolated, baseline, eq_cycle, *tail],)
    invalid += ([isolated, eq_cycle, *tail], [isolated, settings, eq_cycle, *tail],
                [isolated, eq_cycle, baseline, *tail], [isolated, baseline, eq_cycle, *tail[:-1]],
                [isolated, baseline, eq_cycle, eq_cycle, *tail], [isolated, baseline, eq_cycle, *cleanup[1:]],
                [isolated, baseline, gen3, eq_cycle, *tail], [bypassed, baseline, eq_cycle, *tail])
    for word in ("00002000", "00012001", "00002001", "ffffffff"):
        invalid += ([isolated, baseline, eq_cycle.replace("00012000", word), *tail],)
    for field, bad in (("0890", "0894"), ("=00002001", "=00002000"), ("/00002001", "/00012000"),
                       ("0034=40", "0034=44"), ("checks=24", "checks=23")):
        invalid += ([isolated, baseline, eq_cycle.replace(field, bad), *tail],)
    valid += ([isolated, baseline, *tail],)
    for sample in (baseline, settings):
        valid += ([isolated, sample, gen3, *tail],)
        invalid += ([isolated, sample, gen3, *tail[:-1]], [isolated, gen3, sample, *tail],
                    [isolated, sample, gen3, gen3, *tail], [isolated, sample, gating, gen3, *tail],
                    [isolated, sample, gen3, *cleanup[1:]])
        valid += ([isolated, sample, gating, *tail],)
        invalid += ([isolated, sample, gating, *tail[:-1]], [isolated, gating, sample, *tail],
                    [isolated, sample, gating, gating, *tail], [isolated, sample, gating, l2, *tail],
                    [isolated, sample, dbi_exit, gating, *tail], [isolated, sample, gating, *cleanup[1:]])
    valid += ([isolated, baseline, gen3.replace("00000000/81002001", "00002001/00002001"), *tail],)
    invalid += ([isolated, gen3, *tail], [bypassed, baseline, gen3, *tail])
    for field, bad in (("0890", "0894"), ("00002001", "00012000"), ("00000000", "ffffffff"),
                       ("81002001", "ffffffff"), ("pairs=3", "pairs=2"), ("0034=40", "0034=44"),
                       ("checks=12", "checks=11")):
        invalid += ([isolated, baseline, gen3.replace(field, bad), *tail],)
    invalid += ([isolated, gating, *tail], [isolated, baseline, gating[:-1] + "3", *tail],
                [isolated, baseline, gating.replace("c800", "c804"), *tail])
    for value in re.findall(r"[0-9a-f]{8}", gating):
        for bad in ("ffffffff", "0000000", ""):
            invalid += ([isolated, baseline, gating.replace(value, bad), *tail],)
    for change in (l2, dbi_exit):
        valid += ([isolated, baseline, change, *tail],)
        invalid += ([isolated, change, *tail], [isolated, baseline, change, *tail[:-1]],
                    [isolated, settings, change, *tail], [isolated, change, baseline, *tail],
                    [isolated, baseline, change, change, *tail], [isolated, baseline, l2, dbi_exit, *tail],
                    [isolated, baseline, change, *cleanup[1:]])
        for field in re.finditer(r"(?<=[=/])[0-9a-f]+", change):
            bad = change[:field.start()] + "f" * len(field[0]) + change[field.end():]
            invalid += ([isolated, baseline, bad, *tail],)
for value in re.findall("[0-9a-f]{8}", settings):
    for bad in ("ffffffff", "0000000", ""):
        invalid += ([isolated, settings.replace(value, bad), *cal_cleanup[1:]],)
for field in ("pll", "cdr", "offset", "pending"):
    changed = re.sub(field + r"=\S+", field + "=ff", calibrated)
    invalid += ([isolated, changed, clocks, cal_end, perst],)
for field in ("pmu", "gate", "status", "level", "source", "samples"):
    changed = re.sub(field + r"=\S+", field + "=ffffffff", clocks)
    invalid += ([isolated, changed, skipped, perst], [isolated, calibrated, changed, cal_end, perst])
for value in range(256):
    cap = f"DBI capability 0034={value:02x} samples=2"
    lines = [isolated, cap, phy, perst]
    if value >= 64 and not value % 4:
        valid += (lines,)
    else:
        invalid += (lines,)
cap = "DBI capability 0034=40 samples=2"
invalid += ([isolated, cap, perst], [isolated, cap, phy], [isolated, phy, cap, perst],
            [bypassed, cap, phy, perst], [isolated, cap, cap, phy, perst],
            [isolated, cap, phy.replace("00010140", "00010141"), perst],
            [isolated, cap.replace("0034", "0038"), phy, perst],
            [isolated, cap.replace("=40", "=040"), phy, perst],
            [isolated, cap[:-1] + "1", phy, perst], [isolated, cap, *locks[1:]])
eq = "DBI Gen3 0890=00012000 samples=2 0034=40 checks=4"
for word in ("00000000", "00012000", "81000200"):
    valid += ([isolated, eq.replace("00012000", word), phy, perst],)
for field, bad in (("0890", "0894"), ("00012000", "ffffffff"), ("00012000", "12000"),
                   ("samples=2", "samples=1"), ("0034=40", "0034=44"), ("checks=4", "checks=3")):
    invalid += ([isolated, eq.replace(field, bad), phy, perst],)
invalid += ([isolated, eq, perst], [isolated, eq, phy], [isolated, phy, eq, perst],
            [bypassed, eq, phy, perst], [isolated, eq, eq, phy, perst],
            [isolated, eq, phy.replace("00010140", "00010141"), perst],
            [isolated, cap, eq, phy, perst], [isolated, eq, *locks[1:]])
root_port = [isolated, "DBI port headers 0040=00015001 0070=00420010 0034=40 samples=2",
             "DBI port link 0044=00000000 007c=00000013 0098=00000005 00a0=00000003",
             "DBI port timing 08bc=00000000 0b40=0000001a 0b44=000000ea", phy, perst]
valid += (root_port,)
idle_port = [line.replace("DBI port ", "DBI idle ") for line in root_port[1:4]]
idle_port.append("DBI idle lanes 0710=00010020 080c=00000100")
cal_port = [line.replace("DBI idle ", "DBI cal ") for line in idle_port]
cal_port[-1] = "DBI cal lanes 0710=00010000 080c=00000000"
port_pairs = []
timing_reports = []
bridge_reports = []
stage_reports = []
toggle_reports = []
bridge_mem_reports = []
bridge_size_reports = []
bridge_serr_reports = []
bridge_rrs_reports = []
bridge_intx_reports = []
root_setup_reports = []
root_scan_reports = []
scan_marker = "Root scan id=a5a5144d class=06040001 cfg=256 reads=103 setup=15 stop=1 hw_writes=0 removed=1"
root_marker = "DBI root setup rrs=0010 intx=0400 sizes=5 serr=0002 pmcsr=0008 pm_writes=0 writes=14 undo=2 cmd=0"
serr_marker = "DBI SERR 3e=0000/0002/0000 3c=000201ff width=16 writes=2 cmd=0"
rrs_marker = "DBI RRS 8c=0000/0010/0000 8e=0001 width=16 writes=2 cmd=0"
intx_marker = "DBI INTx 04=0000/0400/0000 06=0010 width=16 writes=2 cmd=0"
size_marker = "DBI size 10=ffff0004 14=000000ff 38=ffff8000 1c=e0f0 28=ffffffff pairs=5 restored=5 cmd=0"
size_zero = "DBI size 10=00000004 14=00000000 38=00000000 1c=0000 28=00000000 pairs=5 restored=5 cmd=0"
bridge_mem_marker = "DBI memory 0020=00000000/60506000/00000000 08bc=0 outbound=0 pairs=3"
toggle_marker = "DBI ATU1 base=60000000 limit=605fffff target=60000000 enable=0/1/0 pairs=5 restored=1"
idle_bridge = [
    "DBI idle bridge 0004=00100000 0008=00000001 000c=00010000 0010=00000004 0014=00000000 samples=2",
    "DBI idle windows 0018=00000000 001c=00000000 0020=00000000 0024=00010001 0028=00000000 002c=00000000",
    "DBI idle control 0030=00000000 0038=00000000 003c=000001ff",
    "DBI idle outbound 300004=00000000 300204=00000000 300404=00000000",
]
safe_bridge = idle_bridge + [line.replace("DBI idle ", "DBI cal ") for line in idle_bridge]
stage_marker = "DBI ATU1 base=60000000 limit=605fffff target=60000000 enable=0 pairs=3 restored=1"
bridge_words = [
    "DBI idle bridge 0004=10000004 0008=10000008 000c=00010000 0010=10000010 0014=10000014 samples=2",
    "DBI idle windows 0018=10000018 001c=1000001c 0020=10000020 0024=10000024 0028=10000028 002c=1000002c",
    "DBI idle control 0030=10000030 0038=10000038 003c=1000003c",
    "DBI idle outbound 300004=10300004 300204=10300204 300404=10300404",
    "DBI cal bridge 0004=80000004 0008=80000008 000c=00810000 0010=80000010 0014=80000014 samples=2",
    "DBI cal windows 0018=80000018 001c=8000001c 0020=80000020 0024=80000024 0028=80000028 002c=8000002c",
    "DBI cal control 0030=80000030 0038=80000038 003c=8000003c",
    "DBI cal outbound 300004=80300004 300204=80300204 300404=80300404",
]
fixed_idle = ["DBI idle headers 0040=c9c35001 0070=00420010 0034=40 samples=2",
              "DBI idle link 0044=00000008 007c=00736813 0098=00000000 00a0=00010003",
              "DBI idle timing 08bc=00000000 0b40=0000004c 0b44=000000d2",
              "DBI idle lanes 0710=00010120 080c=000001f0"]
fixed_cal = [line.replace("DBI idle ", "DBI cal ") for line in fixed_idle]
cycle = "DBI timing 0b40=4c/1a/1a/1a/4c 0b44=d2/d2/ea/d2/d2 08bc=0 pairs=7"
for tail in (locks[1:], cal_cleanup[1:]):
    fixed_pair = [isolated, baseline, *fixed_idle, *fixed_cal]
    bridge = [*fixed_pair, *bridge_words, *tail]
    bridge_reports.append(bridge)
    stage = [*fixed_pair, *safe_bridge, stage_marker, *tail]
    stage_reports.append(stage)
    toggle = [*fixed_pair, *safe_bridge, toggle_marker, *tail]
    toggle_reports.append(toggle)
    memory = [*fixed_pair, *safe_bridge, bridge_mem_marker, *tail]
    bridge_mem_reports.append(memory)
    sized_bridge = [*fixed_pair, *safe_bridge, size_marker, *tail]
    zero_bridge = [*fixed_pair, *safe_bridge, size_zero, *tail]
    bridge_size_reports += [sized_bridge, zero_bridge]
    serr_bridge = [*fixed_pair, *safe_bridge, serr_marker, *tail]
    bridge_serr_reports.append(serr_bridge)
    rrs_bridge = [*fixed_pair, *safe_bridge, rrs_marker, *tail]
    bridge_rrs_reports.append(rrs_bridge)
    invalid += ([*fixed_pair, *bridge_words, rrs_marker, *tail],
                [*fixed_pair, *safe_bridge, rrs_marker, rrs_marker, *tail])
    for field, wrong in (("0000/0010", "0010/0010"), ("0000/0010", "0000/0000"),
                         ("0010/0000", "0010/0010"), ("8c=", "8e="), ("8e=0001", "8e=0000"),
                         ("width=16", "width=32"), ("writes=2", "writes=3"), ("cmd=0", "cmd=2"),
                         ("003c=000001ff", "003c=000201ff"), ("300404=0", "300404=8"),
                         (rrs_marker, "bridge-rrs")):
        bad = [record.replace(field, wrong) for record in rrs_bridge]
        assert bad != rrs_bridge
        invalid += (bad,)
    intx_bridge = [*fixed_pair, *safe_bridge, intx_marker, *tail]
    bridge_intx_reports.append(intx_bridge)
    invalid += ([*fixed_pair, *bridge_words, intx_marker, *tail],
                [*fixed_pair, *safe_bridge, intx_marker, intx_marker, *tail])
    for field, wrong in (("0000/0400", "0400/0400"), ("0000/0400", "0000/0000"),
                         ("0400/0000", "0400/0400"), ("04=", "06="), ("06=0010", "06=0000"),
                         ("width=16", "width=32"), ("writes=2", "writes=3"), ("cmd=0", "cmd=2"),
                         ("0004=00100000", "0004=00100400"), ("300404=0", "300404=8"),
                         (intx_marker, "bridge-intx")):
        bad = [record.replace(field, wrong) for record in intx_bridge]
        assert bad != intx_bridge
        invalid += (bad,)
    root_setup = [*fixed_pair, *safe_bridge, root_marker, *tail]
    root_setup_reports.append(root_setup)
    invalid += ([*fixed_pair, *bridge_words, root_marker, *tail],
                [*fixed_pair, *safe_bridge, root_marker, root_marker, *tail])
    for field, wrong in (("rrs=0010", "rrs=0000"), ("intx=0400", "intx=0000"),
                         ("sizes=5", "sizes=4"), ("serr=0002", "serr=0042"),
                         ("pmcsr=0008", "pmcsr=8008"), ("pm_writes=0", "pm_writes=1"),
                         ("writes=14", "writes=15"), ("undo=2", "undo=1"), ("cmd=0", "cmd=2"),
                         ("003c=000001ff", "003c=000201ff"), ("300404=0", "300404=8"),
                         (root_marker, "root-setup")):
        bad = [record.replace(field, wrong) for record in root_setup]
        assert bad != root_setup
        invalid += (bad,)
    root_scan = [*fixed_pair, *safe_bridge, *tail, scan_marker]
    root_scan_reports.append(root_scan)
    invalid += ([*fixed_pair, *bridge_words, *tail, scan_marker],
                [*fixed_pair, *safe_bridge, scan_marker, *tail], [*root_scan, scan_marker])
    for field, wrong in (("a5a5144d", "444414e4"), ("06040001", "00000001"),
                         ("cfg=256", "cfg=4096"), ("reads=103", "reads=104"),
                         ("reads=103", "reads=0"), ("reads=103", "reads=0103"),
                         ("setup=15", "setup=14"), ("stop=1", "stop=0"),
                         ("hw_writes=0", "hw_writes=1"), ("removed=1", "removed=0"),
                         ("003c=000001ff", "003c=000201ff"), ("300404=0", "300404=8"),
                         (scan_marker, "root-scan")):
        bad = [record.replace(field, wrong) for record in root_scan]
        assert bad != root_scan
        invalid += (bad,)
    valid += (bridge, stage, toggle, memory, sized_bridge, zero_bridge, serr_bridge, rrs_bridge, intx_bridge, root_setup, root_scan)
    invalid += ([*fixed_pair, *bridge_words, serr_marker, *tail],)
    for field, wrong in (("0000/0002", "0002/0002"), ("0000/0002", "0000/0042"),
                         ("0002/0000", "0002/0002"), ("3c=000201ff", "3c=00020100"),
                         ("width=16", "width=32"), ("writes=2", "writes=3"), ("cmd=0", "cmd=2"),
                         ("003c=000001ff", "003c=000201ff"), ("300404=0", "300404=8"),
                         (serr_marker, "bridge-serr")):
        bad = [line.replace(field, wrong) for line in serr_bridge]
        assert bad != serr_bridge
        invalid += (bad,)
    invalid += ([*fixed_pair, *bridge_words, size_marker, *tail],)
    for field, wrong in (("ffff0004", "ffff0000"), ("ffff0004", "f0ff0004"),
                         ("000000ff", "000000fe"), ("ffff8000", "fffffc00"),
                         ("ffff8000", "fffe8000"), ("e0f0", "e0f1"), ("28=ffffffff", "28=fffffffff"),
                         ("28=ffffffff", "28=0fffff7f"), ("pairs=5", "pairs=4"),
                         ("restored=5", "restored=4"), ("cmd=0", "cmd=2"),
                         ("300204=0", "300204=8"), ("0010=00000004", "0010=00000000"),
                         (size_marker, "bridge-size")):
        bad = [line.replace(field, wrong) for line in sized_bridge]
        assert bad != sized_bridge
        invalid += (bad,)
    invalid += ([*fixed_pair, *bridge_words, bridge_mem_marker, *tail],)
    for field, wrong in (("60506000", "60606000"), ("6000/00000000", "6000/60506000"),
                         ("08bc=0 ", "08bc=1 "), ("outbound=0", "outbound=1"),
                         ("pairs=3", "pairs=2"), ("300204=0", "300204=8"),
                         ("0004=0", "0004=8"), ("0020=00000000 ", "0020=60506000 ")):
        bad = [line.replace(field, wrong) for line in memory]
        assert bad != memory
        invalid += (bad,)
    invalid += ([*fixed_pair, *bridge_words, toggle_marker, *tail],)
    for field, wrong in (("enable=0/1/0", "enable=0/0/0"), ("enable=0/1/0", "enable=0/1/1"),
                         ("pairs=5", "pairs=4"), ("restored=1", "restored=0"),
                         ("300204=0", "300204=8"), ("0004=0", "0004=8")):
        invalid += ([line.replace(field, wrong) for line in toggle],)
    invalid += ([*fixed_pair, *bridge_words, stage_marker, *tail],)
    for field in ("base=6", "limit=6", "target=6", "enable=0", "pairs=3", "restored=1", "300204=0", "0004=0"):
        invalid += ([line.replace(field, field[:-1] + "8") for line in stage],)
    invalid += ([*fixed_pair, *bridge_words[4:], *bridge_words[:4], *tail],
                [*fixed_pair, *bridge_words, *bridge_words, *tail])
    for i, line in enumerate(bridge_words, len(fixed_pair)):
        for word in re.finditer(r"=[0-9a-f]{8}", line):
            bad = line[:word.start()] + "=ffffffff" + line[word.end():]
            invalid += ([*bridge[:i], bad, *bridge[i+1:]],)
        for old, new in (("000c=0001", "000c=0000"), ("000c=0081", "000c=0082"),
                         ("300204=", "300404="), ("samples=2", "samples=1")):
            if old in line:
                invalid += ([*bridge[:i], line.replace(old, new), *bridge[i+1:]],)
    port_pairs.append([*fixed_pair, *tail])
    report = [*fixed_pair, cycle, *tail]
    timing_reports.append(report)
    valid += (port_pairs[-1], report)
    invalid += ([*fixed_pair, cycle, cycle, *tail], [isolated, baseline, *fixed_cal, *fixed_idle, cycle, *tail])
    for i, line in enumerate(report[2:11], 2):
        for word in re.finditer(r"[=/]([0-9a-f]+)", line):
            last = word.end() - 1
            bad = line[:last] + ("1" if line[last] == "0" else "0") + line[last+1:]
            invalid += ([*report[:i], bad, *report[i+1:]],)
    pair = [isolated, baseline, *idle_port, *cal_port, *tail]
    port_pairs.append(pair)
    valid += (pair,)
    invalid += ([isolated, baseline, *cal_port, *idle_port, *tail],
                [isolated, settings, *idle_port, *cal_port, *tail],
                [isolated, baseline, *idle_port, *idle_port, *tail])
    for i, line in enumerate(pair[2:10], 2):
        for word in re.finditer(r"=[0-9a-f]{8}", line):
            bad = line[:word.start()] + "=ffffffff" + line[word.end():]
            invalid += ([*pair[:i], bad, *pair[i+1:]],)
        if " lanes " in line:
            for bad in ("0714=", "080c="):
                invalid += ([*pair[:i], line.replace("0710=", bad), *pair[i+1:]],)
for i, line in enumerate(root_port[1:4], 1):
    for word in re.findall(r"=[0-9a-f]{8}", line):
        invalid += ([*root_port[:i], line.replace(word, "=ffffffff"), *root_port[i+1:]],)
for bad in ("00020010", "00410010", "00420001"):
    invalid += ([isolated, root_port[1].replace("00420010", bad), *root_port[2:]],)
invalid += ([*root_port[:2], root_port[3], root_port[2], phy, perst],
            [isolated, root_port[1].replace("samples=2", "samples=1"), *root_port[2:]])


def check_report(lines, *args):
    log = "".join(f"[ 1.0] shiba-wlan-pcie: {line}\n" for line in lines)
    return subprocess.run(["sh", "-c", check, "shiba-wlan-pcie.sh", *args],
                          text=True, input=log, capture_output=True)


def check_snapshot_case(lines):
    proc = check_report(lines)
    if lines in valid:
        assert proc.returncode == 0 and proc.stdout == lines[0] + "\n"
    else:
        assert proc.returncode != 0 and not proc.stdout


expected_reports = {"powered-source": [powered], "powered-reset": [powered_reset],
                    "powered-cal": [powered_cal, powered_cleanup], "powered-sequence": powered_sequences,
                    "retain": [retained], "release": [released], "mode": modes, "linkdown": selectors,
                    "pending": transfers, "qch": qchannels, "mnak": master_naks,
                    "root-port": [root_port], "port-cal": port_pairs, "port-timing": timing_reports,
                    "link-state": state_reports, "bridge": bridge_reports, "atu-stage": stage_reports,
                    "atu-toggle": toggle_reports, "bridge-mem": bridge_mem_reports,
                    "bridge-size": bridge_size_reports, "bridge-serr": bridge_serr_reports,
                    "bridge-rrs": bridge_rrs_reports,
                    "bridge-intx": bridge_intx_reports, "root-setup": root_setup_reports,
                    "root-scan": root_scan_reports, "route": route_reports,
                    "windows": window_reports, "id": id_reports,
                    "header": header_reports, "inventory": inventory_reports, "caps": cap_reports, "bars": bar_reports,
                    "rom": [rom_report, rom_zero],
                    "rom-size": rom_sizes,
                    "extcfg": [extcfg_report, extcfg_zero],
                    "pcie-ctl": [ctl_report, ctl_zero],
                    "rcb": [rcb_report, rcb_status],
                    "ep-intx": [ep_intx_report],
                    "common-clock": [common_clock_report],
                    "retrain": retrain_reports,
                    "pci-read": [pci_report, pci_zero, pci_msix],
                    "ep-scan": [ep_scan],
                    "live-scan": [live_scan],
                    "claim": [claim_report],
                    "match": [match_report],
                    "owned-layout": [owned_report],
                    "owned-decode": [owned_decode_report],
                    "owned-chipid": [owned_chipid_report],
                    "live-config": [config_report],
                    "pci-ext": [pci_extended],
                    "pci-vc": vc_reports,
                    "pme": [pme_report],
                    "extcaps": [ext_short, ext_list, ext_long],
                    "l1ss": [l1_report, l1_absent],
                    "selector": [selector_report, selector_zero], "page": [page_report],
                    "chipid": [chipid_report], "erom": erom_reports, "oobr": router_reports,
                    "coreinfo": core_reports, "erom1": [table], "erom2": [interfaces, limit_report],
                    "erom2-cores": [core_interfaces, core_distance],
                    "oobr-cores": [router_cores],
                    "assign": [assign_report], "layout": [layout_report], "decode": [decode_report],
                    **train_reports}
def check_expected_cases(item):
    kind, reports = item
    for lines in reports:
        for expected in expected_reports:
            proc = check_report(lines, "--expect", expected)
            assert (proc.returncode == 0) == (kind == expected)
            assert proc.stdout == (isolated + "\n" if kind == expected else "")
        for i in range(len(lines)):
            proc = check_report(lines[:i] + lines[i+1:], "--expect", kind)
            assert proc.returncode and not proc.stdout


# These parser cases share no device or files. Limit concurrency to
# a few shell pipelines and collect every assertion in input order.
with ThreadPoolExecutor(max_workers=4) as pool:
    list(pool.map(check_snapshot_case, valid + invalid))
    list(pool.map(check_expected_cases, expected_reports.items()))
assert check_report(powered_cleanup, "--expect", "cal").returncode
print("WLAN snapshots accepted, incomplete or mismatched reports rejected.")
