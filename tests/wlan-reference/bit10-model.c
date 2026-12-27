// SPDX-License-Identifier: GPL-2.0-only
/* Workstation only. No device access or kernel write permissions. */
#include <stdbool.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>

#define HOST_BIT10
#define CONFIG_SHIBA_WLAN_RETAIN_TEST 1
#ifdef HOST_RELEASE
#define CONFIG_SHIBA_WLAN_RELEASE_TEST 1
#ifdef HOST_TRAIN
#ifdef HOST_EROM2_CORES
#define TEST_ACTION SHIBA_WLAN_EROM2_CORES
#elif defined(HOST_EROM2)
#define TEST_ACTION SHIBA_WLAN_EROM2
#elif defined(HOST_EROM1)
#define TEST_ACTION SHIBA_WLAN_EROM1
#elif defined(HOST_COREINFO)
#define TEST_ACTION SHIBA_WLAN_COREINFO
#elif defined(HOST_OOBR_CORES)
#define TEST_ACTION SHIBA_WLAN_OOBR_CORES
#elif defined(HOST_OOBR)
#define TEST_ACTION SHIBA_WLAN_OOBR
#elif defined(HOST_EROM)
#define TEST_ACTION SHIBA_WLAN_EROM
#elif defined(HOST_CHIPID)
#define TEST_ACTION SHIBA_WLAN_CHIPID
#elif defined(HOST_DECODE)
#define TEST_ACTION SHIBA_WLAN_DECODE
#elif defined(HOST_LAYOUT)
#define TEST_ACTION SHIBA_WLAN_LAYOUT
#elif defined(HOST_ASSIGN)
#define TEST_ACTION SHIBA_WLAN_ASSIGN
#elif defined(HOST_BARS)
#define TEST_ACTION SHIBA_WLAN_BARS
#elif defined(HOST_PAGE)
#define TEST_ACTION SHIBA_WLAN_PAGE
#elif defined(HOST_ROM_SIZE)
#define TEST_ACTION SHIBA_WLAN_ROM_SIZE
#elif defined(HOST_ROM)
#define TEST_ACTION SHIBA_WLAN_ROM
#elif defined(HOST_EXTCFG)
#define TEST_ACTION SHIBA_WLAN_EXTCFG
#elif defined(HOST_L1SS)
#define TEST_ACTION SHIBA_WLAN_L1SS
#elif defined(HOST_EXTCAPS)
#define TEST_ACTION SHIBA_WLAN_EXTCAPS
#elif defined(HOST_PME)
#define TEST_ACTION SHIBA_WLAN_PME
#elif defined(HOST_PCI_VC)
#define TEST_ACTION SHIBA_WLAN_PCI_VC
#elif defined(HOST_PCI_EXT)
#define TEST_ACTION SHIBA_WLAN_PCI_EXT
#elif defined(HOST_PCI_READ)
#define TEST_ACTION SHIBA_WLAN_PCI_READ
#elif defined(HOST_RETRAIN)
#define TEST_ACTION SHIBA_WLAN_RETRAIN
#elif defined(HOST_COMMON_CLOCK)
#define TEST_ACTION SHIBA_WLAN_COMMON_CLOCK
#elif defined(HOST_EP_INTX)
#define TEST_ACTION SHIBA_WLAN_EP_INTX
#elif defined(HOST_RCB)
#define TEST_ACTION SHIBA_WLAN_RCB
#elif defined(HOST_PCIE_CTL)
#define TEST_ACTION SHIBA_WLAN_PCIE_CTL
#elif defined(HOST_SELECTOR)
#define TEST_ACTION SHIBA_WLAN_SELECTOR
#elif defined(HOST_CAPS)
#define TEST_ACTION SHIBA_WLAN_CAPS
#elif defined(HOST_INVENTORY)
#define TEST_ACTION SHIBA_WLAN_INVENTORY
#elif defined(HOST_HEADER)
#define TEST_ACTION SHIBA_WLAN_HEADER
#elif defined(HOST_ID)
#define TEST_ACTION SHIBA_WLAN_ID
#elif defined(HOST_WINDOWS)
#define TEST_ACTION SHIBA_WLAN_WINDOWS
#elif defined(HOST_ROUTE)
#define TEST_ACTION SHIBA_WLAN_ROUTE
#else
#define TEST_ACTION SHIBA_WLAN_TRAIN
#endif
#define HIGH_CHECKS 20
#elif defined(HOST_MNAK)
#ifdef HOST_LINK_STATE
#define TEST_ACTION SHIBA_WLAN_LINK_STATE
#else
#define TEST_ACTION SHIBA_WLAN_MNAK
#endif
#define HIGH_CHECKS 17
#elif defined(HOST_QCH)
#define TEST_ACTION SHIBA_WLAN_QCH
#define HIGH_CHECKS 15
#elif defined(HOST_PENDING)
#define TEST_ACTION SHIBA_WLAN_PENDING
#define HIGH_CHECKS 13
#elif defined(HOST_LINKDOWN)
#define TEST_ACTION SHIBA_WLAN_LINKDOWN
#define HIGH_CHECKS 11
#elif defined(HOST_MODE)
#define TEST_ACTION SHIBA_WLAN_MODE
#define HIGH_CHECKS 9
#else
#define TEST_ACTION SHIBA_WLAN_RELEASE
#define HIGH_CHECKS 7
#endif
#else
#define TEST_ACTION SHIBA_WLAN_RETAIN
#endif
static bool bit10_blocked;
static int bit10_result;
#include "fixture.h"

enum scenario {
    CLEAN_SET, WRITE_REJECTED, WRITE_DROPPED, WRITE_LATE_ERROR,
    PRE_READ_ERROR, PRE_UNEXPECTED, PRE_PIN,
    C800_IO, C800_DRIFT, C800_WRONG, C800_PMU, C800_PIN,
    REPLY_IO, REPLY_BIT_LOST, REPLY_FOREIGN, REPLY_INVALID,
    REPEATED_IO, REPEATED_MISMATCH, STABLE_INVALID,
    DOWN_BIT_LOST, DOWN_FOREIGN, DOWN_ACTIVE, CLOCK_CHANGE, CLOCK_IO,
    ISOLATE_BIT_LOST, ISOLATE_FOREIGN,
    ISOLATE_ERROR, ISOLATE_RETRY, ISOLATE_STUCK,
    RESTART_ISOLATED, RESTART_ACTIVE,
#ifdef HOST_RELEASE
    BAD_DELAY, HIGH_ERROR, HIGH_LATE, HIGH_DROP, LOW_ERROR, LOW_LATE,
    LOW_DROP, LOW_STUCK, LOW_READ, PULSE_PMU, PULSE_PIN, LTSSM_ON, LTSSM_IO,
    LINK_IO, LINK_DRIFT, LOST_LOW,
#ifdef HOST_MODE
    IDLE_MODE, MODE_DROP, MODE_NAK_ONLY, CLEAR_DROP, AUTO_CLEAR, MODE_FOREIGN, MODE_SWITCH,
#ifdef HOST_LINKDOWN
    MODE_FULL, SELECT_DROP, SELECT_FSM, SELECT_RESET, DESELECT_DROP, RESET_MODE_LOST,
    DESELECT_MODE_LOST, RESET_FOREIGN,
#ifdef HOST_PENDING
    PENDING_DROP, PENDING_RESET, PENDING_FOREIGN, PENDING_STUCK, PENDING_SELECTOR_LOST,
    CLEAR_SELECTOR_LOST, CLEAR_MODE_LOST,
#ifdef HOST_QCH
    QCH_RESET, QCH_DROP, QCH_FOREIGN, QCH_STUCK, QCH_PENDING_LOST, QCH_RESTORE_PENDING_LOST,
    QCH_RESTORE_MODE_LOST, QCH_RESTORE_SELECTOR_LOST, QCH_RESERVED,
#ifdef HOST_MNAK
    MNAK_RESET, MNAK_DROP, MNAK_FOREIGN, MNAK_QCH_RESET, MNAK_STUCK, MNAK_CLEAR_MODE,
    MNAK_CLEAR_SELECTOR, MNAK_CLEAR_PENDING, MNAK_CLEAR_QCH,
#ifdef HOST_LINK_STATE
    LINK_STATE_IO, LINK_STATE_DRIFT, LINK_STATE_L0,
#endif
#endif
#endif
#endif
#endif
#endif
#endif
    SCENARIO_END
};
static const u32 unqualified[] = {0, 0xc1, 0x400, 0x4c1, 0x601, 0x6c1, ~0U};
static enum scenario scenario;
static unsigned position, requests, samples_taken, calls, successes;
/* The simulated hardware latch is independent of the software expectation. */
static u32 latch;
static bool measuring;
static bool sampling;
static unsigned guards, start_pin;

#ifdef HOST_RELEASE
static bool releasing, active_ok;
static unsigned raised, lowered, waits, ltssm, active_checks, pulse_start;
static unsigned link_reads, link_gaps;
typedef uint64_t u64;
#ifdef HOST_TRAIN
#include "train-model.h"
#else
static u64 ktime_get_ns(void) { abort(); }
#endif

#ifdef HOST_MODE
#include "mode-model.h"
#else
static u32 link_sample(void *p)
{
    static const unsigned offsets[] = {0x3bc, 0x3a0, 0x74, 0x3a8, 0x474};
    static const unsigned checks[] = {1, 2, 5, 6, 8, 9};
    unsigned phase = link_reads / 10, i = link_reads % 5;

    assert(phase < 3 && p == apb + offsets[i] && !active_ok);
    assert(ltssm == checks[link_reads / 5] && active_checks == ltssm);
    assert(link_gaps == (link_reads + 5) / 10);
    assert(raised == (phase != 0) && waits == raised && reset_high == (phase == 1));
    assert(lowered == (phase == 2) && gen3_live == 0x12000 && latch == 0x400);
    link_reads++;
    if (scenario == LINK_IO && position == link_reads) return ~0U;
    /* Distinct synthetic words reveal offset or phase swaps in the report. */
    u32 value = ((phase + 1) << 16) | offsets[i];
    return scenario == LINK_DRIFT && position == link_reads ? value ^ 1 : value;
}

#endif

/* Model the driven line separately from a GPIO setter's return code. */
static int gpiod_set_raw_value_cansleep(struct gpio_desc *pin, int value)
{
    assert(releasing && pin == &rst && powered && rst.taken && en.taken && clkreq.taken);
    assert(hold_l2 == 0xf00 && hold_exit == 1 && gen3_live == 0x12000);
    assert(input == 4 && source == 7 && !strcmp(hold_order, "LXG"));
    assert(latch == 0x400 && requests == 1 && gating_reads == 4);
#ifdef HOST_TRAIN
    return train_reset(value);
#endif
    if (value) {
        assert(value == 1 && ltssm == 3 && link_reads == 10 && !raised++ && !reset_high);
        if (scenario == HIGH_ERROR) return -EIO;
        if (scenario != HIGH_DROP) reset_high = true;
        return scenario == HIGH_LATE ? -EIO : 0;
    }
    assert(raised && ++lowered <= 2);
    if (scenario == LOW_STUCK || (scenario == LOW_ERROR && lowered == 1)) return -EIO;
    if (scenario != LOW_DROP || lowered != 1) reset_high = false;
#ifdef HOST_MODE
    if (!reset_high && scenario == AUTO_CLEAR) mode_word = 0;
    if (!reset_high && scenario == MODE_SWITCH) mode_word = mode_readback ^ 0x10;
#ifdef HOST_LINKDOWN
    if (!reset_high && (scenario == AUTO_CLEAR || scenario == SELECT_RESET)) selector = 0;
    if (!reset_high && scenario == RESET_MODE_LOST) mode_word = 0;
    if (!reset_high && scenario == RESET_FOREIGN) selector = 3;
#ifdef HOST_PENDING
    if (!reset_high && (scenario == AUTO_CLEAR || scenario == SELECT_RESET ||
                        scenario == PENDING_RESET)) pending_word = 0;
    if (!reset_high && scenario == PENDING_SELECTOR_LOST) selector = 0;
#ifdef HOST_QCH
    if (!reset_high && (scenario == AUTO_CLEAR || scenario == SELECT_RESET ||
                        scenario == PENDING_RESET || scenario == QCH_RESET)) qch_word = 0x577;
    if (!reset_high && scenario == QCH_PENDING_LOST) pending_word = 0;
#ifdef HOST_MNAK
    if (!reset_high && (scenario == AUTO_CLEAR || scenario == SELECT_RESET ||
                        scenario == PENDING_RESET || scenario == QCH_RESET ||
                        scenario == MNAK_RESET)) mnak_word = 0;
    if (!reset_high && scenario == MNAK_QCH_RESET) qch_word = 0x577;
#endif
#endif
#endif
#endif
#endif
    if (scenario == LOW_READ && lowered == 1) pin_fail = pin_step + 1;
    return scenario == LOW_LATE && lowered == 1 ? -EIO : 0;
}
#endif

static int observe(struct regmap *map, unsigned reg, unsigned *word)
{
    int ret = regmap_read(map, reg, word);

    if (ret)
        return ret;
    *word |= latch;
#ifdef HOST_RELEASE
#ifdef HOST_TRAIN
    if (releasing) return train_guard(*word);
#endif
    if (releasing) {
        active_checks++;
        if ((scenario == PULSE_PMU && position == active_checks) ||
            (scenario == LOST_LOW && active_checks >= 8 + position))
            *word &= ~0x400U;
        assert(!active_ok);
        active_ok = *word == 0x401;
    }
#endif
    if (sampling) {
        assert(pin_step == start_pin + 4 * (guards % 2 + 1));
        if (++guards == position && scenario == C800_PMU)
            *word ^= 0x400;
    }
    if (scenario == RESTART_ACTIVE)
        *word |= 1;
    if (measuring) {
        unsigned n = samples_taken++;

        if (!n && scenario == PRE_READ_ERROR)
            return -EIO;
        if (!n && scenario == PRE_UNEXPECTED)
            *word |= 0x400;
        if (n && scenario == STABLE_INVALID)
            *word = unqualified[position - 1];
        if (n == position || n == position + 2) {
            if (scenario == REPEATED_IO)
                return -EIO;
            if (scenario == REPEATED_MISMATCH)
                *word |= 0x200;
        }
        if (n && n == position) {
            if (scenario == REPLY_IO)
                return -EIO;
            if (scenario == REPLY_BIT_LOST)
                *word &= ~0x400U;
            if (scenario == REPLY_FOREIGN)
                *word |= 0x200;
            if (scenario == REPLY_INVALID)
                *word = ~0U;
        }
    }
    if (settle && !clears && down_samples == position) {
        if (scenario == DOWN_ACTIVE)
            *word = 0x401;
        if (scenario == DOWN_BIT_LOST)
            *word &= ~0x400U;
        if (scenario == DOWN_FOREIGN)
            *word |= 0x200;
    }
    if (clears && scenario == ISOLATE_BIT_LOST)
        *word &= ~0x400U;
    if (clears && scenario == ISOLATE_FOREIGN)
        *word |= 0x200;
    return 0;
}

/* Delegate isolation to the existing mock and model bit 10 separately. */
static int request(struct regmap *map, unsigned reg, u32 mask, u32 value)
{
    if (mask == 1)
        return regmap_update_bits(map, reg, mask, value);
    assert(map == &pmu && reg == 0x3ec8 && mask == 0x400 && value == mask);
    assert(!requests && !latch && samples_taken == 1);
    assert(gating_reads == 2 && gating_waits == 1 && guards == 2);
    assert(powered && low && rst.taken && en.taken && clkreq.taken);
    assert(seq_trial && programmed == 83 && nak && hold_l2 == 0xf00);
    assert(hold_exit == 1 && gen3_live == 0x2001 && !strcmp(hold_order, "LX"));
    assert(input == 4 && source == 7 && level == 0x15 && gate == 0x10141);
    requests++;
    if (scenario == WRITE_REJECTED)
        return -EIO;
    if (scenario != WRITE_DROPPED)
        latch = value;
    return scenario == WRITE_LATE_ERROR ? -EIO : 0;
}

struct shiba_phy_io;
struct shiba_phy_pll_trace;
static int measure_retain(struct shiba_phy_io *regs);
static int measure_gating(const struct shiba_phy_io *regs, u32 *word);
#ifdef HOST_RELEASE
static int measure_release(struct shiba_phy_io *regs, struct shiba_phy_pll_trace *t);
#endif

static u32 read_gating(void)
{
    assert(sampling && !measuring && gating_reads < 4 && guards == gating_reads + 1);
    assert(requests == gating_reads / 2 && latch == requests * 0x400);
    assert(gating_waits == (gating_reads + 1) / 2);
    assert(powered && low && !settle && !access_lost && nak && programmed == 83);
    assert(hold_l2 == 0xf00 && hold_exit == 1 && !strcmp(hold_order, "LX"));
    assert(input == 4 && source == 7 && level == 0x15 && gate == 0x10141);
    gating_reads++;
    if (scenario == C800_IO && position == gating_reads)
        return ~0U;
    if ((scenario == C800_DRIFT && position == gating_reads) ||
        (scenario == C800_WRONG && position == (gating_reads + 1) / 2))
        return 0x420;
    return 0x421;
}

static void c800_delay(unsigned min, unsigned max)
{
#ifdef HOST_TRAIN
    if (releasing) {
        train_delay(min, max);
        return;
    }
#endif
#ifdef HOST_RELEASE
    if (releasing) {
        if (min == 10) {
#ifdef HOST_MODE
            assert(max == 20 && phase_reads[mode_phase()] == 5);
#else
            assert(max == 20 && link_reads == 5 + 10 * link_gaps);
#endif
            link_gaps++;
            return;
        }
        assert(reset_high && ltssm == 4 && !waits++ && min == 15000 && max == 17000);
        return;
    }
#endif
    if (sampling) {
        assert(min == 10 && max == 20 && gating_reads == 2 * gating_waits + 1);
        gating_waits++;
    }
    usleep_range(min, max);
}

#ifdef HOST_LINK_STATE
static unsigned state_phase, state_reads;
static u32 state_sample(void *p)
{
    unsigned n = phase_reads[state_phase];
    bool link = p == apb + 0x2c8;
    unsigned step = state_phase * 4 + (n == 10 ? 2 : 0) + link + 1;
    assert((n == 5 || n == 10) && link == (state_reads % 2));
    assert(ltssm == phase_start[state_phase] + (n == 10) && !active_ok);
    assert(reset_high == (state_phase > 0 && state_phase < FIRST_LOW));
    assert(gen3_live == 0x12000 && latch == 0x400 && requests == 1);
    assert(hold_l2 == 0xf00 && hold_exit == 1 && source == 7 && input == 4);
    state_reads++;
    if (scenario == LINK_STATE_IO && position == step) return ~0U;
    if (scenario == LINK_STATE_L0 && link && position == step / 2) return 0x11;
    /* Unrelated high bits can change within a pair. */
    u32 value = (n == 5 ? 0x4080 : 0x8140) | (link ? 0x23 + state_phase : state_phase % 4);
    return scenario == LINK_STATE_DRIFT && position == step ? value ^ 1 : value;
}
#endif

static u32 read_bit10(void *p)
{
    assert(!bit10_blocked);
#ifdef HOST_TRAIN
    if (releasing) return train_read(p);
    if (p == bridge_page + 0x34/4) p = dbi_word;
    if (p == bridge_page + 0x890/4) p = eq_word;
#endif
#ifdef HOST_RELEASE
    if (releasing) {
#ifdef HOST_LINK_STATE
        if (p == apb + 0x2e8 || p == apb + 0x2c8) return state_sample(p);
        if (p != apb + 0x54) state_phase = mode_phase();
#endif
        if (p != apb + 0x54) return link_sample(p);
        assert(active_ok);
        active_ok = false;
        assert(reset_high == (raised && !lowered));
        assert(!reset_high || (waits ? ltssm >= 4 && ltssm < HIGH_CHECKS : ltssm == 3));
        ltssm++;
        if (ltssm == position && scenario == LTSSM_ON) return 1;
        if (ltssm == position && scenario == LTSSM_IO) return ~0U;
        return 0;
    }
#endif
    return p == status + 0x100 ? read_gating() : readl(p);
}

static void write_bit10(u32 v, void *p)
{
    assert(!bit10_blocked && p != status + 0x100);
#ifdef HOST_TRAIN
    if (releasing) {
        train_write(v, p);
        return;
    }
    if (p == bridge_page + 0x890/4) p = eq_word;
#endif
#ifdef HOST_RELEASE
#ifdef HOST_MODE
    if (releasing) {
        write_mode(v, p);
        return;
    }
#endif
    assert(!releasing && !reset_high && p != apb + 0x54);
#endif
    writel(v, p);
}

#define regmap_update_bits request
#define regmap_read observe
#define usleep_range c800_delay
#define readl read_bit10
#ifdef HOST_PCIE_CTL
#define readb(p) ctl_read(p, 1)
#define readw(p) ctl_read(p, 2)
#endif
#define writel write_bit10
#ifdef HOST_DECODE
#define writew decode_write
#elif defined(HOST_COMMON_CLOCK)
#define writew ccc_write
#elif defined(HOST_EP_INTX)
#define writew intx_write
#elif defined(HOST_RCB)
#define writew rcb_write
#elif defined(HOST_PME)
#define writew pme_write
#else
#define writew(v, p) do { (void)(v); (void)(p); assert(0); } while (0)
#endif
#ifdef HOST_RELEASE
#include "pci-read-model.h"
#endif
#include "driver.h"

#ifdef HOST_RELEASE
static int measure_release(struct shiba_phy_io *regs, struct shiba_phy_pll_trace *t)
{
    assert(!releasing && regs->release_test && regs->retained == latch);
    /* None of the isolated PHY actions may enter live PCI setup. */
    assert(!shiba_direct_config(regs) && !shiba_config_route(regs));
    assert(shiba_config_base(regs, false) == regs->bridge);
    assert(shiba_config_base(regs, true) == regs->cfg);
    assert(!regs->uncertain && delay_checks == 1 && !raised);
    releasing = true;
    pulse_start = pin_step;
    if (scenario == PULSE_PIN) pin_fail = pulse_start + position;
    assert(!regs->bar0_page);
    int ret = shiba_release_cycle(regs, t);
    /* The surrounding hold model counts groups of four low-pin checks.
     * A high PERST check samples direction and level separately. */
#ifdef HOST_TRAIN
    assert(regs->train_test && regs->state_test && regs->mnak_test);
    assert(regs->bars_test == (TEST_ACTION == SHIBA_WLAN_BARS));
    assert(regs->erom2_cores_test == (TEST_ACTION == SHIBA_WLAN_EROM2_CORES));
    assert(regs->erom1_test == (TEST_ACTION == SHIBA_WLAN_EROM1 || regs->erom2_cores_test));
    assert(regs->erom2_test == (TEST_ACTION == SHIBA_WLAN_EROM2));
    assert(regs->coreinfo_test == (TEST_ACTION == SHIBA_WLAN_COREINFO || regs->erom1_test || regs->erom2_test));
    assert(regs->oobr_cores_test == (TEST_ACTION == SHIBA_WLAN_OOBR_CORES));
    assert(regs->oobr_test == (TEST_ACTION == SHIBA_WLAN_OOBR || regs->oobr_cores_test || regs->coreinfo_test));
    if (!ret && regs->page_test)
        assert(regs->bar0_page == (regs->coreinfo_test ? 0x18007000U :
                                   regs->oobr_test ? 0x18006000U : 0x18000000U));
    assert(regs->erom_test == (TEST_ACTION == SHIBA_WLAN_EROM || regs->oobr_test));
    assert(regs->chipid_test == (TEST_ACTION == SHIBA_WLAN_CHIPID || regs->erom_test));
    assert(regs->decode_test == (TEST_ACTION == SHIBA_WLAN_DECODE || regs->chipid_test));
    assert(regs->layout_test == (TEST_ACTION == SHIBA_WLAN_LAYOUT || regs->decode_test));
    assert(regs->assign_test == (TEST_ACTION == SHIBA_WLAN_ASSIGN || regs->layout_test));
    assert(regs->page_test == (TEST_ACTION == SHIBA_WLAN_PAGE || regs->chipid_test));
    assert(regs->rom_size_test == (TEST_ACTION == SHIBA_WLAN_ROM_SIZE));
    assert(regs->rom_test == (TEST_ACTION == SHIBA_WLAN_ROM || regs->rom_size_test));
    assert(regs->extcfg_test == (TEST_ACTION == SHIBA_WLAN_EXTCFG));
    assert(regs->l1ss_test == (TEST_ACTION == SHIBA_WLAN_L1SS));
    assert(regs->extcaps_test == (TEST_ACTION == SHIBA_WLAN_EXTCAPS || regs->l1ss_test));
    assert(regs->pme_test == (TEST_ACTION == SHIBA_WLAN_PME));
    assert(regs->pci_vc_test == (TEST_ACTION == SHIBA_WLAN_PCI_VC));
    assert(regs->pci_ext_test == (TEST_ACTION == SHIBA_WLAN_PCI_EXT || regs->pci_vc_test));
    assert(!!regs->pci == (TEST_ACTION == SHIBA_WLAN_PCI_READ || regs->pci_ext_test || regs->pme_test));
    assert(regs->rcb_test == (TEST_ACTION == SHIBA_WLAN_RCB));
    assert(regs->ep_intx_test == (TEST_ACTION == SHIBA_WLAN_EP_INTX));
    assert(regs->retrain_test == (TEST_ACTION == SHIBA_WLAN_RETRAIN));
    assert(regs->common_clock_test == (TEST_ACTION == SHIBA_WLAN_COMMON_CLOCK || regs->retrain_test));
    assert(regs->pcie_ctl_test == (TEST_ACTION == SHIBA_WLAN_PCIE_CTL || regs->rcb_test ||
                                    regs->ep_intx_test || regs->common_clock_test || regs->pci));
    assert(regs->selector_test == (TEST_ACTION == SHIBA_WLAN_SELECTOR || regs->page_test));
    assert(regs->caps_test == (TEST_ACTION == SHIBA_WLAN_CAPS || regs->rom_test || regs->extcfg_test ||
                               regs->extcaps_test || regs->pcie_ctl_test || regs->selector_test ||
                               regs->bars_test || regs->assign_test));
    assert(regs->inventory_test == (TEST_ACTION == SHIBA_WLAN_INVENTORY || regs->caps_test));
    assert(regs->header_test == (TEST_ACTION == SHIBA_WLAN_HEADER || regs->inventory_test));
    assert(regs->windows_test == (TEST_ACTION == SHIBA_WLAN_WINDOWS));
    assert(regs->route_test == (TEST_ACTION == SHIBA_WLAN_ROUTE || TEST_ACTION == SHIBA_WLAN_ID ||
                                regs->windows_test || regs->header_test));
    train_result(ret, regs->uncertain);
#else
    if (scenario == CLEAN_SET)
        assert(pin_step == pulse_start + (TEST_ACTION == SHIBA_WLAN_MNAK ||
                                          TEST_ACTION == SHIBA_WLAN_LINK_STATE ? 135 :
                                          TEST_ACTION == SHIBA_WLAN_QCH ? 117 :
                                          TEST_ACTION == SHIBA_WLAN_PENDING ? 99 :
                                          TEST_ACTION == SHIBA_WLAN_LINKDOWN ? 81 :
                                          TEST_ACTION == SHIBA_WLAN_MODE ? 63 : 45));
#endif
    if (scenario == PULSE_PIN) assert(pin_step >= pin_fail);
    pin_step = pulse_start;
    pin_fail = 0;
    releasing = false;
    bit10_blocked = regs->uncertain;
    return ret;
}
#endif

static int measure_gating(const struct shiba_phy_io *regs, u32 *word)
{
    assert(regs->retain_test && !regs->uncertain && regs->retained == latch);
    assert(samples_taken == (requests ? 3U : 0U));
    start_pin = pin_step;
    if (scenario == C800_PIN && requests == (position - 1) / 8)
        pin_fail = start_pin + (position - 1) % 8 + 1;
    sampling = true;
    int ret = shiba_gating_pair(regs, word);
    sampling = false;
    return ret;
}

static int measure_retain(struct shiba_phy_io *regs)
{
    assert(regs->retain_test && !regs->retained && !regs->uncertain);
    measuring = true;
    if (scenario == PRE_PIN)
        pin_fail = pin_step + position;
    int ret = shiba_phy_retain(regs);
    measuring = false;
    bit10_blocked = regs->uncertain;
    return ret;
}

#ifdef HOST_RETAIN_LINK
#include "link-model.h"
#endif

#define main control_main
#include "cases.h"
#undef main

static int shiba_wlan_sample(struct shiba_wlan_clocks *c, struct shiba_wlan_elbi *e,
                             enum shiba_wlan_action action)
{
    assert(c && e && action == TEST_ACTION && !calls);
    calls++;
    powered = true;
    bool bad_down = scenario >= DOWN_BIT_LOST && scenario <= DOWN_ACTIVE;
    input_test(SHIBA_WLAN_SEQUENCE, bad_down ? DOWN_OTHER : DOWN_PMU, NULL);
    return bit10_result;
}

/* Use the actual one-shot guard. A new process models new kernel state. */
#undef pr_info
#undef pr_err
#define pr_info(...) successes++
#define pr_err(...) do {} while (0)
typedef uint64_t u64;
typedef atomic_int atomic_t;
#define ATOMIC_INIT(value) (value)
#define atomic_xchg atomic_exchange
#include "trigger.h"

static bool logged(const char *text)
{
    for (unsigned i = 0; i < errors; i++)
        if (strstr(messages[i], text))
            return true;
    return false;
}

static void run(void)
{
    bool stale = scenario == RESTART_ISOLATED || scenario == RESTART_ACTIVE;
    bool c800 = scenario >= C800_IO && scenario <= C800_PIN;
    unsigned affected = scenario == C800_WRONG ? position * 2 :
                        scenario == C800_DRIFT ? position + (position & 1) :
                        scenario == C800_PIN ? (position - 1) / 4 + 1 : position;
    bool pre = (scenario >= PRE_READ_ERROR && scenario <= PRE_PIN) || (c800 && affected <= 2);
    bool recheck = scenario >= REPLY_IO && scenario <= STABLE_INVALID;
    bool blocked = scenario >= REPEATED_IO && scenario <= STABLE_INVALID;
    bool bad_down = scenario >= DOWN_BIT_LOST && scenario <= DOWN_ACTIVE;
    bool changed = !pre && scenario != WRITE_REJECTED && scenario != WRITE_DROPPED;

    assert(shiba_wlan_phy_trial(&port, &rst, &en, NULL, TEST_ACTION) == -EINVAL);
#ifdef HOST_RELEASE
    bad_delay = scenario == BAD_DELAY;
#ifdef HOST_MODE
    if (scenario == IDLE_MODE) idle_mode = 0x10;
#endif
#endif
    latch = stale ? BIT(10) : 0;
    if (scenario == CLOCK_CHANGE || scenario == CLOCK_IO) {
        post_fail = position;
        post_invalid = scenario == CLOCK_IO;
    }
    if (scenario == ISOLATE_ERROR) cleanup = ISOLATION_WRITE;
    if (scenario == ISOLATE_RETRY) cleanup = ISOLATION_RETRY;
    if (scenario == ISOLATE_STUCK) cleanup = ISOLATION_STUCK;
    assert(shiba_wlan_trigger(TEST_ACTION, 0) == -EINVAL && !calls);
#ifdef HOST_ID
    if (id_case == ID_RESOURCE) {
        cfg_resource_fault = position;
        if (position == 4) cfg_res.start += 0x1000;
        if (position == 5) cfg_res.len /= 2;
    }
#endif
    int ret = shiba_wlan_trigger(TEST_ACTION, 1);
#ifdef HOST_RELEASE
    assert(!pci_locked && !pci_allocation);
#endif
    assert(shiba_wlan_trigger(SHIBA_WLAN_ROOT_PORT, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_PORT_CAL, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_BRIDGE, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_PORT_TIMING, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_MNAK, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_LINK_STATE, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_TRAIN, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_ROUTE, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_ID, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_HEADER, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_INVENTORY, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_CAPS, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_BARS, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_ASSIGN, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_LAYOUT, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_DECODE, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_WINDOWS, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_ATU_STAGE, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_ATU_TOGGLE, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_BRIDGE_MEM, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_QCH, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_PENDING, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_LINKDOWN, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_MODE, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_RELEASE, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_RETAIN, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_PERST, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_POWERED_SEQUENCE, 1) == -EALREADY);
    assert(calls == 1 && !mapped && !claims && !low && !en.taken && !rst.taken && !clkreq.taken);
#ifdef HOST_TRAIN
#ifdef HOST_ID
#ifdef HOST_CHIPID
    assert(!chip_claimed && !chip_mapped);
#endif
    if (id_case == ID_RESOURCE) {
        assert(ret < 0 && !sets && !id_transactions && !id_writes && !requests && !successes);
        return;
    }
#endif
    train_cleanup(ret);
    return;
#endif
#ifdef HOST_MODE
    assert(successes == mode_success());
#ifdef HOST_LINK_STATE
    if (scenario >= LINK_STATE_IO) {
        unsigned step = scenario == LINK_STATE_L0 ? position * 2 : position;
        unsigned phase = (step - 1) / 4;
        int error = scenario == LINK_STATE_L0 ? -EBUSY : scenario == LINK_STATE_IO ? -EIO : -EAGAIN;
        assert(ret == error && !reports && logged("ELBI link state error="));
        assert(state_reads == (scenario == LINK_STATE_DRIFT ? 4 * (phase + 1) : 2 * ((step + 1) / 2)));
        assert(raised == !!phase && lowered == raised && !reset_high && !bit10_blocked);
        assert(mode_sets == (phase >= 2) && mode_clears == mode_sets && !mode_word);
        assert(selections == (phase >= 3) && deselections == selections && !selector);
        assert(pending_sets == (phase >= 4) && pending_clears == pending_sets && !pending_word);
        assert(qch_sets == (phase >= 5) && qch_restores == qch_sets && qch_word == 0x577);
        assert(mnak_sets == (phase >= 6) && mnak_clears == mnak_sets && !mnak_word);
        assert(requests == 1 && clears == 1 && pmu.value == 0xc0 && latch == 0x400);
        assert(!strcmp(hold_order, "LXGgxl") && !nak && settle == 1);
        assert(!level && gate == 0x10140 && down_writes == 10 && restore_writes == 1);
        return;
    }
    if (mode_success()) assert(state_reads == 4 * MODE_PAIRS);
#endif
    if (scenario == CLEAN_SET || scenario >= HIGH_ERROR) {
        check_mode(ret);
        return;
    }
#else
    assert(successes == (scenario == CLEAN_SET));
#endif
#ifdef HOST_RELEASE
    assert(delay_checks == 1);
    if (bad_delay) {
        assert(ret == -ENODEV && !requests && !sets && !raised && !reports);
        return;
    }
    if (scenario >= HIGH_ERROR) {
        bool no_high = (scenario == PULSE_PIN && position <= 12) ||
                       ((scenario == PULSE_PMU || scenario == LTSSM_ON ||
                         scenario == LTSSM_IO) && position <= 3) ||
                       ((scenario == LINK_IO || scenario == LINK_DRIFT) && position <= 10);
        bool unsafe = scenario == LOW_STUCK || scenario == LTSSM_ON || scenario == LTSSM_IO ||
                      scenario == LOST_LOW || (scenario == PULSE_PMU && position == 8) ||
                      (scenario == PULSE_PIN && position >= 34 && position <= 37);
        if (scenario == LINK_IO) assert(link_reads == position);
        if (scenario == LINK_DRIFT)
            assert(link_reads == position + ((position - 1) % 10 < 5 ? 5 : 0));
        assert(raised == !no_high && !!lowered == !!raised);
        assert(reset_high == (scenario == LOW_STUCK));
        assert(bit10_blocked == unsafe && ret < 0 && !reports && errors);
        assert(requests == 1 && clears == 1 && pmu.value == 0xc0 && latch == 0x400);
        if (unsafe) {
            assert(!strcmp(hold_order, "LXG") && !down_writes && !restore_writes);
        } else {
            assert(!strcmp(hold_order, "LXGgxl") && !nak && settle == 1);
            assert(!level && gate == 0x10140 && down_writes == 10);
        }
        return;
    }
    if (scenario == CLEAN_SET) {
        assert(raised == 1 && lowered == 1 && waits == 1 && !reset_high);
        assert(ltssm == 10 && active_checks == 10 && reports == 10);
        assert(link_reads == 30 && link_gaps == 3);
        assert(!strcmp(info[1], "PERST levels=0/1/1/0 ltssm=0 checks=10 delay_us=15000-17000\n"));
        const char *labels[] = {"before", "high", "low"};
        for (unsigned i = 1; i <= 3; i++) {
            char expected[192];
            snprintf(expected, sizeof(expected),
                     "ELBI %s 03bc=%04x03bc 03a0=%04x03a0 0074=%04x0074 "
                     "03a8=%04x03a8 0474=%04x0474 samples=2\n", labels[i-1], i, i, i, i, i);
            assert(!strcmp(info[1+i], expected));
        }
    } else if (scenario < DOWN_BIT_LOST || stale) {
        assert(!raised && !waits && !ltssm);
    }
#endif
    assert(latch == (changed ? 0x400U : 0U));
    if (stale) {
        assert(ret == -EBUSY && !requests && !sets && !clears && !steps && !reports);
        return;
    }
    assert(requests == !pre && sets == 1);
    assert(clears == (scenario == ISOLATE_RETRY || scenario == ISOLATE_STUCK ? 2U : 1U));
    assert(pmu.value == (scenario == ISOLATE_STUCK ? 1 : 0xc0));
    if (scenario == ISOLATE_RETRY) assert(ret == -EAGAIN);
    if (scenario == ISOLATE_STUCK || scenario == ISOLATE_ERROR) assert(ret == -EIO);
    if (c800) {
        assert(samples_taken == (pre ? 0U : 3U));
        assert(gating_reads == affected - (scenario == C800_PMU || scenario == C800_PIN));
        assert(logged("unexpected UDBG c800=00000420") == (scenario == C800_WRONG));
    } else if (pre)
        assert(samples_taken == (scenario != PRE_PIN));
    else
        assert(samples_taken == (recheck ? 5U : 3U));
    assert(bit10_blocked == blocked);
    if (scenario == CLEAN_SET) {
        assert(gating_reads == 4 && guards == 4 && gating_waits == 2);
        unsigned extra = TEST_ACTION == SHIBA_WLAN_RELEASE ? 4 : 0;
        assert(!ret && !errors && reports == 6 + extra);
        assert(!strcmp(info[0], "PMU bit 10 active=00000401 samples=2 "
                                "c800=00000421/00000421 pairs=2 restart required\n"));
        assert(strstr(info[2 + extra], "checks=24\n"));
        assert(strstr(info[4 + extra], "pmu=000004c1"));
        assert(!strcmp(info[5 + extra], "PMA cal isolation=000004c0 analog=skipped\n"));
    } else {
        assert(ret < 0 && errors && !reports);
        assert(logged("restart required"));
        assert(logged("uncertain=1") == blocked);
        assert(logged("clocks_restored=0") == (blocked || bad_down || post_fail));
        assert(logged("isolation=0 ") == (!blocked && scenario < ISOLATE_BIT_LOST));
    }
    if (blocked) {
        assert(!strcmp(hold_order, "LX") && !down_writes && !restore_writes);
        return;
    }
    bool unwind = scenario >= WRITE_REJECTED && scenario <= REPLY_INVALID;
    assert(!strcmp(hold_order, unwind ? "LXxl" : "LXGgxl"));
    assert(hold_l2 == 0xc00 && !hold_exit && gen3_live == 0x2001 && !nak);
    assert(input == 4 && source == 7 && settle == 1 && down_writes == 10 && access_lost);
    if (bad_down) {
        assert(!post_down_reads && !restore_writes && gate == 0x10141 && level == 0x14);
    } else if (post_fail) {
        assert(post_step == post_fail && gate == 0x10140);
        assert(restore_writes == (post_fail > 2 * POST_COUNT));
        assert(level == (restore_writes ? 0U : 0x14U));
    } else {
        assert(post_step == 4 * POST_COUNT && restore_writes == 1 && down_samples == 7);
        assert(!level && gate == 0x10140);
    }
}

#ifdef HOST_PCI_READ
/* No rejected operation may reach pci_sample(), even without the PCI wrappers. */
static void check_pci_bounds(void)
{
    struct shiba_pci_probe probe = {0};
    struct shiba_phy_io regs = { .pci = &probe, .bridge = bridge_page, .cfg = cfg_word };
    static const int bad[][2] = {
        {-1, 1}, {-4, 4}, {0, -1}, {0, 0}, {0, 3}, {0, 8}, {1, 2}, {2, 4},
        {0xfd, 4}, {0xff, 2}, {0x100, 1}, {0x100, 4}, {0x7fffffff, 4},
    };
    for (unsigned i = 0; i < 2; i++) {
        struct pci_bus *bus = &probe.bus[i];
        u32 value;
        *bus = (struct pci_bus){ .number = i, .sysdata = &regs, .ops = &shiba_pci_ops };
        for (unsigned j = 0; j < ARRAY_SIZE(bad); j++)
            assert(bus->ops->read(bus, 0, bad[j][0], bad[j][1], &value) == PCIBIOS_BAD_REGISTER_NUMBER);
        for (unsigned fn = 1; fn <= 255; fn++) {
            assert(pci_bus_read_config_dword(bus, fn, 0, &value) == PCIBIOS_DEVICE_NOT_FOUND);
            assert(value == ~0U);
        }
        assert(bus->ops->write(bus, 0, 4, 2, 0) == PCIBIOS_SET_FAILED);
        const struct shiba_pci_field field = { 0x34, 1, 0x40 };
        struct shiba_pci_walk walk = { .bus = bus, .next = &field, .left = 1 };
        probe.walk = &walk;
        assert(bus->ops->write(bus, 0, 4, 2, 0) == PCIBIOS_SET_FAILED);
        assert(walk.failed);
        /* A matching read after a fault must not reach even the link register. */
        assert(bus->ops->read(bus, 0, 0x34, 1, &value) == PCIBIOS_DEVICE_NOT_FOUND);
        walk.failed = false;
        assert(bus->ops->read(bus, 0, 0x34, 2, &value) == PCIBIOS_DEVICE_NOT_FOUND);
        assert(walk.failed);
        walk.failed = false;
        assert(bus->ops->read(bus, 0, 0xfc, 1, &value) == PCIBIOS_DEVICE_NOT_FOUND);
        assert(walk.failed);
        walk.failed = false;
        assert(bus->ops->read(bus, 1, 0x34, 1, &value) == PCIBIOS_DEVICE_NOT_FOUND);
        assert(walk.failed);
        walk.failed = false;
        walk.left = 0;
        assert(bus->ops->read(bus, 0, 0x34, 1, &value) == PCIBIOS_DEVICE_NOT_FOUND);
        assert(walk.failed);
        walk.failed = false;
        walk.left = 1;
        walk.bus = &probe.bus[1 - i];
        assert(bus->ops->read(bus, 0, 0x34, 1, &value) == PCIBIOS_DEVICE_NOT_FOUND);
        assert(walk.failed);
        /* Offset 100 is only mapped for the current size read. */
        walk.failed = false;
        walk.bus = bus;
        assert(!bus->ops->map_bus(bus, 0, 0x100));
        const struct shiba_pci_field ext = { 0x100, 4, 0 };
        walk.next = &ext;
        assert(bus->ops->map_bus(bus, 0, 0x100) == (void *)(i ? cfg_word + 64 : bridge_page + 64));
        assert(!bus->ops->map_bus(bus, 0, 0x104));
#ifdef HOST_PCI_EXT
        /* Check the walk restriction even inside the larger mapping. */
        struct shiba_pci_field hdr = { i ? 0x300 : 0x170, 4, 0 };
        walk.next = &hdr;
        assert(!bus->ops->map_bus(bus, 0, hdr.where));
        regs.pci_ext_test = true;
        assert(bus->ops->map_bus(bus, 0, hdr.where) ==
               (void *)((i ? cfg_word : bridge_page) + hdr.where / 4));
        assert(!bus->ops->map_bus(bus, 0, i ? 0x140 : 0x164));
        hdr.size = 2;
        assert(!bus->ops->map_bus(bus, 0, hdr.where));
        hdr.size = 4;
        hdr.where--;
        assert(!bus->ops->map_bus(bus, 0, hdr.where));
        hdr.where += 5;
        assert(!bus->ops->map_bus(bus, 0, hdr.where));
        walk.vc_sample = true;
        hdr.where = 0x164;
        assert(!bus->ops->map_bus(bus, 0, hdr.where));
        regs.pci_vc_test = true;
        for (hdr.where = 0x100; hdr.where <= 0x300; hdr.where += 4) {
            unsigned pos = hdr.where;
            bool valid = i && (pos == 0x164 || pos == 0x168 || pos == 0x170 ||
                               pos == 0x17c || pos == 0x188 || pos == 0x194 || pos == 0x1a0);
            assert(!!bus->ops->map_bus(bus, 0, pos) == valid);
        }
        walk.vc_sample = false;
        regs.pci_vc_test = false;
        regs.pci_ext_test = false;
        walk.next = &ext;
#endif
        assert(!bus->ops->map_bus(bus, 1, 0x100));
        assert(bus->ops->read(bus, 0, 0x100, 2, &value) == PCIBIOS_DEVICE_NOT_FOUND);
        assert(walk.failed && !bus->ops->map_bus(bus, 0, 0x100));
        walk.failed = false;
        walk.left = 0;
        assert(!bus->ops->map_bus(bus, 0, 0x100));
        probe.walk = NULL;
        assert(!bus->ops->map_bus(bus, 0, 0x100));
        struct pci_bus other = *bus;
        assert(pci_bus_read_config_dword(&other, 0, 0, &value) == PCIBIOS_DEVICE_NOT_FOUND);
        bus->number = 2;
        assert(pci_bus_read_config_dword(bus, 0, 0, &value) == PCIBIOS_DEVICE_NOT_FOUND);
    }
}
#endif

int main(void)
{
    unsigned count = 0;
#ifdef HOST_RETAIN_LINK
    return run_link_cases();
#endif
#ifdef HOST_PCI_READ
    check_pci_bounds();
#endif
#ifdef HOST_TRAIN
    train_mapping = true;
#ifdef HOST_ID
    id_mapping = true;
    for (id_case = ID_OK; id_case < ID_END; id_case++) {
        unsigned limit = id_cases();
#ifdef HOST_CHIPID
        /* Page and decode run the individual fault matrices separately. */
        if (id_case == ID_RESOURCE) limit = 7;
        else if (id_case != ID_OK && id_case != DECODE_STUCK && id_case < CHIP_CHECK) continue;
#endif
#elif defined(HOST_ROUTE)
    for (route_case = ROUTE_OK; route_case < ROUTE_END; route_case++) {
        unsigned limit = route_cases();
#else
    for (train_case = TRAIN_L0; train_case < TRAIN_END; train_case++) {
        unsigned limit = train_cases();
#endif
#else
    for (scenario = CLEAN_SET; scenario < SCENARIO_END; scenario++) {
        unsigned limit = 1;
        if (scenario == C800_PIN)
            limit = 16;
        else if (scenario == C800_WRONG)
            limit = 2;
        else if (scenario == PRE_PIN || scenario == C800_IO || scenario == C800_PMU ||
                 scenario == C800_DRIFT)
            limit = 4;
        else if (scenario == STABLE_INVALID)
            limit = ARRAY_SIZE(unqualified);
        else if (scenario >= REPLY_IO && scenario <= DOWN_ACTIVE)
            limit = 2;
        else if (scenario == CLOCK_CHANGE || scenario == CLOCK_IO)
            limit = 4 * POST_COUNT;
#ifdef HOST_RELEASE
        else if (scenario == PULSE_PMU || scenario == LTSSM_ON || scenario == LTSSM_IO)
            limit = 10;
        else if (scenario == PULSE_PIN)
            limit = 45;
        else if (scenario == LINK_IO || scenario == LINK_DRIFT)
            limit = 30;
        else if (scenario == LOST_LOW)
            limit = 2;
#ifdef HOST_MODE
        if (scenario == PULSE_PMU || scenario == LTSSM_ON || scenario == LTSSM_IO)
            limit = 4 + 2 * MODE_PAIRS;
        else if (scenario == PULSE_PIN)
            limit = 18 * FIRST_LOW + 9;
        else if (scenario == LINK_IO || scenario == LINK_DRIFT)
            limit = 10 * MODE_PAIRS;
        else if (scenario == MODE_FOREIGN)
            limit = 5 * MODE_PAIRS;
#ifdef HOST_LINK_STATE
        else if (scenario >= LINK_STATE_IO)
            limit = (scenario == LINK_STATE_L0 ? 2 : 4) * MODE_PAIRS;
#endif
#endif
#endif
#endif
        for (position = 1; position <= limit; position++) {
            pid_t child = fork();
            assert(child >= 0);
            if (!child) {
                run();
                _exit(0);
            }
            int status;
            assert(waitpid(child, &status, 0) == child);
            if (!WIFEXITED(status) || WEXITSTATUS(status)) {
#ifdef HOST_ID
                fprintf(stderr, "ID case %d position %u failed\n", id_case, position);
#elif defined(HOST_TRAIN)
                fprintf(stderr, "Training case %d position %u failed\n", train_case, position);
#else
                fprintf(stderr, "Bit 10 scenario %d position %u failed\n", scenario, position);
#endif
                return 1;
            }
            count++;
        }
    }
    const char *name = TEST_ACTION == SHIBA_WLAN_RELEASE ? "PERST release" : "bit 10";
#ifdef HOST_TRAIN
    name = "training";
#ifdef HOST_EROM2_CORES
    name = "NCI EROM1 core interfaces";
#elif defined(HOST_EROM2)
    name = "NCI EROM2 router interfaces";
#elif defined(HOST_EROM1)
    name = "NCI EROM1 inventory";
#elif defined(HOST_COREINFO)
    name = "NCI EROM1 first pair";
#elif defined(HOST_OOBR_CORES)
    name = "NCI router descriptors";
#elif defined(HOST_OOBR)
    name = "NCI OOB router";
#elif defined(HOST_EROM)
    name = "NCI EROM pointer";
#elif defined(HOST_CHIPID)
    name = "ChipCommon ID";
#elif defined(HOST_DECODE)
    name = "memory decoding";
#elif defined(HOST_LAYOUT)
    name = "live address layout";
#elif defined(HOST_ASSIGN)
    name = "endpoint BAR assignment";
#elif defined(HOST_BARS)
    name = "endpoint BAR sizing";
#elif defined(HOST_PAGE)
    name = "BAR0 page switch";
#elif defined(HOST_ROM_SIZE)
    name = "PCI expansion ROM sizing";
#elif defined(HOST_ROM)
    name = "PCI expansion ROM base and interrupt line";
#elif defined(HOST_EXTCFG)
    name = "extended configuration header";
#elif defined(HOST_L1SS)
    name = "L1SS timing";
#elif defined(HOST_EXTCAPS)
    name = "extended capability list";
#elif defined(HOST_PME)
    name = "endpoint PME";
#elif defined(HOST_VC_SINGLE)
    name = "PCI VC0 only";
#elif defined(HOST_PCI_VC)
    name = "PCI VC maximum";
#elif defined(HOST_PCI_EXT)
    name = "PCI extended discovery";
#elif defined(HOST_PCI_READ)
    name = "PCI bus reads";
#elif defined(HOST_RETRAIN)
    name = "retrain";
#elif defined(HOST_COMMON_CLOCK)
    name = "common clock";
#elif defined(HOST_EP_INTX)
    name = "endpoint INTx";
#elif defined(HOST_RCB)
    name = "endpoint RCB";
#elif defined(HOST_PCIE_CTL)
    name = "PCIe control and access width";
#elif defined(HOST_SELECTOR)
    name = "BAR0 selector and SPROM control";
#elif defined(HOST_CAPS)
    name = "endpoint capabilities";
#elif defined(HOST_INVENTORY)
    name = "endpoint inventory";
#elif defined(HOST_HEADER)
    name = "endpoint header";
#elif defined(HOST_ID)
    name = "endpoint ID";
#elif defined(HOST_WINDOWS)
    name = "memory windows";
#elif defined(HOST_ROUTE)
    name = "route";
#endif
#endif
#ifdef HOST_MODE
    /* A stale exit mode must stop the unpowered probe before mapping DBI. */
    const struct shiba_wlan_elbi elbi = {.soft_reset = 15, .device_type = 4};
    dbi_trial = true;
    idle_mode = 1;
    assert(shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_ROOT_PORT) == -EBUSY);
    waited = 0;
    assert(shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_PORT_CAL) == -EBUSY);
    waited = 0;
    assert(shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_BRIDGE) == -EBUSY);
    waited = 0;
    assert(shiba_wlan_perst_test(&port, &elbi, SHIBA_WLAN_PORT_TIMING) == -EBUSY);
    assert(!sets && !dbi_reads && !mapped && !claims && !low && !en.taken && !rst.taken);
    name = mnak_test ? "master NAK" : qch_test ? "Q-channel" : transferring ? "transfer pending" :
           selecting ? "link-down selector" :
           mode_readback == 1 ? "L1 mode (exit bit only)" : "L1 mode (both bits)";
#ifdef HOST_LINK_STATE
    name = "link state";
#endif
#endif
    printf("WLAN %s driver passed %u simulated boots with one-shot and retained-bit checks.\n",
           name, count);
    return 0;
}
