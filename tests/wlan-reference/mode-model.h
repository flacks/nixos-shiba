// SPDX-License-Identifier: GPL-2.0-only
/* Included by the release model. Controller state is independent of the driver. */
#ifdef HOST_LINKDOWN
static const bool selecting = true;
#else
static const bool selecting = false;
#endif
#ifdef HOST_PENDING
static const bool transferring = true;
static unsigned pending_clears;
#else
static const bool transferring = false;
#endif
#ifdef HOST_QCH
static const bool qch_test = true;
static unsigned qch_restores;
#else
static const bool qch_test = false;
#endif
#ifdef HOST_MNAK
static const bool mnak_test = true;
static unsigned mnak_clears;
#else
static const bool mnak_test = false;
#endif
/* Each additional register contributes a high pair and a rollback pair. */
enum { FIRST_LOW = (HIGH_CHECKS - 3) / 2, MODE_PAIRS = 2 * FIRST_LOW - 1,
       RESET_PAIR = MODE_PAIRS - 3, HELD_PAIR = RESET_PAIR - 1, QRESET_PAIR = HELD_PAIR - 1 };
static u32 pending_word, qch_word = 0x577, mnak_word;
static unsigned pending_sets, qch_sets, mnak_sets;
static unsigned mode_sets, mode_clears, phase_reads[MODE_PAIRS], phase_start[MODE_PAIRS];
static unsigned selections;
#ifdef HOST_LINKDOWN
static unsigned deselections;
#endif
static u32 mode_word, selector;
#ifdef HOST_EXIT_ONLY
static const u32 mode_readback = 1;
#else
static const u32 mode_readback = 0x11;
#endif

static bool mode_success(void)
{
#ifdef HOST_MNAK
    if (scenario == MNAK_RESET) return true;
#endif
#ifdef HOST_QCH
    if (scenario == QCH_RESET) return true;
#endif
#ifdef HOST_PENDING
    if (scenario == PENDING_RESET) return true;
#endif
#ifdef HOST_LINKDOWN
    if (scenario == SELECT_RESET) return true;
#endif
    return scenario == CLEAN_SET || scenario == AUTO_CLEAR;
}

static unsigned mode_phase(void)
{
    if (!raised) return 0;
    if (mnak_sets && !lowered) return 6;
    if (qch_sets && !lowered) return 5;
    if (pending_sets && !lowered) return 4;
    if (selections && !lowered) return 3;
    if (!lowered) return mode_sets ? 2 : 1;
    if (selecting) {
#ifdef HOST_MNAK
        if (mnak_sets && phase_reads[7] < 10) return 7;
#endif
        if (qch_sets && phase_reads[QRESET_PAIR] < 10) return QRESET_PAIR;
        if (pending_sets && phase_reads[HELD_PAIR] < 10) return HELD_PAIR;
        if (selections && phase_reads[RESET_PAIR] < 10) return RESET_PAIR;
        return phase_reads[RESET_PAIR+1] < 10 ? RESET_PAIR+1 : RESET_PAIR+2;
    }
    return phase_reads[3] < 10 ? 3 : 4;
}

static u32 link_sample(void *p)
{
    static const unsigned offsets[] = {0x3bc, 0x3a0, 0x74, 0x3a8, 0x474};
    unsigned phase = mode_phase(), n = phase_reads[phase]++;
    unsigned i = n % 5, index = phase * 10 + n + 1;

    assert(n < 10 && p == apb + offsets[i] && !active_ok);
    assert(reset_high == (phase > 0 && phase < FIRST_LOW));
    assert(waits == !!phase);
    assert(gen3_live == 0x12000 && latch == 0x400 && requests == 1);
    assert(hold_l2 == 0xf00 && hold_exit == 1 && source == 7 && input == 4);
    if (!n) phase_start[phase] = ltssm;
    assert(ltssm == phase_start[phase] + n / 5);
    link_reads++;
    if (scenario == LINK_IO && position == index) return ~0U;
    u32 value = i == 0 ? mode_word : i == 1 ? selector : i == 2 ? pending_word :
                i == 3 ? qch_word : mnak_word;
    if (scenario == MODE_FOREIGN && position == phase * 5 + i + 1)
        return value ^ 0x80;
    return scenario == LINK_DRIFT && position == index ? value ^ 1 : value;
}

static void write_mode(u32 v, void *p)
{
    assert(!active_ok && gen3_live == 0x12000);
    assert(latch == 0x400 && hold_l2 == 0xf00 && hold_exit == 1);
#ifdef HOST_MNAK
    if (p == apb + 0x474) {
        assert(mode_sets == 1 && mode_word == 1 && !mode_clears);
        assert(selections == 1 && selector == 2 && !deselections);
        assert(pending_sets == 1 && pending_word == 1 && !pending_clears);
        assert(qch_sets == 1 && !qch_word && !qch_restores);
        if (v) {
            assert(v == 1 && !mnak_word && !mnak_sets++ && reset_high && !lowered);
            assert(ltssm == 15 && active_checks == 15 && phase_reads[5] == 10);
            if (scenario != MNAK_DROP) mnak_word = scenario == MNAK_FOREIGN ? 3 : 1;
        } else {
            assert(!reset_high && lowered && mnak_word == 1 && !mnak_clears++);
            assert(mnak_sets == 1 && phase_reads[7] == 10 && ltssm == phase_start[7] + 2);
            if (scenario != MNAK_STUCK) mnak_word = 0;
            if (scenario == MNAK_CLEAR_MODE) mode_word = 0;
            if (scenario == MNAK_CLEAR_SELECTOR) selector = 0;
            if (scenario == MNAK_CLEAR_PENDING) pending_word = 0;
            if (scenario == MNAK_CLEAR_QCH) qch_word = 0x577;
        }
        return;
    }
#endif
    assert(!mnak_word);
#ifdef HOST_QCH
    if (p == apb + 0x3a8) {
        assert(mode_sets == 1 && mode_word == 1 && !mode_clears);
        assert(selections == 1 && selector == 2 && !deselections);
        assert(pending_sets == 1 && pending_word == 1 && !pending_clears);
        if (!v) {
            assert(qch_word == 0x577 && !qch_sets++ && reset_high && !lowered);
            assert(ltssm == 13 && active_checks == 13 && phase_reads[4] == 10);
            if (scenario != QCH_DROP) qch_word = scenario == QCH_FOREIGN ? 0x70 : 0;
            if (scenario == QCH_RESERVED) qch_word = 0x1000;
        } else {
            assert(v == 0x577 && !qch_word && !reset_high && lowered && !qch_restores++);
            assert(qch_sets == 1 && phase_reads[QRESET_PAIR] == 10);
            assert(ltssm == phase_start[QRESET_PAIR] + 2);
            if (scenario != QCH_STUCK) qch_word = 0x577;
            if (scenario == QCH_RESTORE_PENDING_LOST) pending_word = 0;
            if (scenario == QCH_RESTORE_MODE_LOST) mode_word = 0;
            if (scenario == QCH_RESTORE_SELECTOR_LOST) selector = 0;
        }
        return;
    }
#endif
    assert(qch_word == 0x577);
#ifdef HOST_PENDING
    if (p == apb + 0x74) {
        assert(mode_sets == 1 && mode_word == 1 && !mode_clears);
        assert(selections == 1 && selector == 2 && !deselections);
        if (v) {
            assert(v == 1 && !pending_word && !pending_sets++ && reset_high && !lowered);
            assert(ltssm == 11 && active_checks == 11 && phase_reads[3] == 10);
            if (scenario != PENDING_DROP) pending_word = scenario == PENDING_FOREIGN ? 2 : 1;
        } else {
            assert(!reset_high && lowered && pending_word == 1 && !pending_clears++);
            assert(pending_sets == 1 && phase_reads[HELD_PAIR] == 10);
            assert(ltssm == phase_start[HELD_PAIR] + 2);
            if (scenario != PENDING_STUCK) pending_word = 0;
            if (scenario == CLEAR_SELECTOR_LOST) selector = 0;
            if (scenario == CLEAR_MODE_LOST) mode_word = 0;
        }
        return;
    }
#endif
    assert(!pending_word);
#ifdef HOST_LINKDOWN
    if (p == apb + 0x3a0) {
        assert(mode_sets == 1 && mode_word == 1 && !mode_clears);
        if (v) {
            assert(v == 2 && !selector && !selections++ && reset_high && !lowered);
            assert(ltssm == 9 && active_checks == 9 && phase_reads[2] == 10);
            if (scenario != SELECT_DROP) selector = scenario == SELECT_FSM ? 1 : 2;
        } else {
            assert(!reset_high && lowered && selector == 2 && selections == 1 && !deselections++);
            assert(phase_reads[RESET_PAIR] == 10 && ltssm == phase_start[RESET_PAIR] + 2);
            if (scenario != DESELECT_DROP) selector = 0;
            if (scenario == DESELECT_MODE_LOST) mode_word = 0;
        }
        return;
    }
#endif
    assert(p == apb + 0x3bc && !selector);
    if (v) {
        assert(v == 0x11 && !mode_word && reset_high && waits == 1 && !lowered);
        assert(ltssm == 7 && active_checks == 7 && !mode_sets++);
        assert(phase_reads[0] == 10 && phase_reads[1] == 10 && link_gaps == 2);
        if (scenario != MODE_DROP) mode_word = mode_readback;
        if (scenario == MODE_NAK_ONLY) mode_word = 0x10;
#ifdef HOST_LINKDOWN
        if (scenario == MODE_FULL) mode_word = 0x11;
#endif
    } else {
        unsigned low_phase = MODE_PAIRS - 2;
        assert(!reset_high && lowered && mode_sets == 1);
#ifdef HOST_LINKDOWN
        assert(mode_word == (scenario == MODE_FULL ? 0x11 : 1));
#else
        assert(mode_word == mode_readback);
#endif
        if (mode_word == 1) assert(phase_reads[2] == 10 && scenario != MODE_SWITCH);
        assert(phase_reads[low_phase] == 10 && ltssm == phase_start[low_phase] + 2 && !mode_clears++);
        if (scenario != CLEAR_DROP) mode_word = 0;
    }
}

static bool logged(const char *text);

#ifdef HOST_LINKDOWN
#include "linkdown-model.h"
#else
static void check_mode(int ret)
{
    if (scenario == IDLE_MODE) {
        assert(ret == -EBUSY && !requests && !sets && !raised && !reports);
        return;
    }
    if (scenario == CLEAN_SET || scenario == AUTO_CLEAR) {
        assert(!ret && !errors && reports == 12 && !reset_high);
        assert(mode_sets == 1 && mode_clears == (scenario != AUTO_CLEAR) && !mode_word);
        assert(ltssm == 14 && active_checks == 14 && link_reads == 50 && link_gaps == 5);
        assert(!strcmp(info[1], "PERST levels=0/1/1/0 ltssm=0 checks=14 delay_us=15000-17000\n"));
        const char *labels[] = {"before", "high", "changed", "low", "restored"};
        for (unsigned i = 0; i < 5; i++) {
            char expected[192];
            unsigned word = i == 2 || (i == 3 && scenario != AUTO_CLEAR) ? mode_readback : 0;
            snprintf(expected, sizeof(expected),
                     "ELBI %s 03bc=%08x 03a0=00000000 0074=00000000 "
                     "03a8=00000577 0474=00000000 samples=2\n", labels[i], word);
            assert(!strcmp(info[2+i], expected));
        }
    } else {
        bool sample = scenario == LINK_IO || scenario == LINK_DRIFT;
        bool no_high = (scenario == PULSE_PIN && position <= 12) ||
                       ((scenario == PULSE_PMU || scenario == LTSSM_ON ||
                         scenario == LTSSM_IO) && position <= 3) ||
                       (sample && position <= 10) || (scenario == MODE_FOREIGN && position <= 5);
        bool unsafe = scenario == LOW_STUCK || scenario == LTSSM_ON || scenario == LTSSM_IO ||
                      scenario == LOST_LOW || (scenario == PULSE_PMU && position >= 10) ||
                      (scenario == PULSE_PIN && position >= 44) || (sample && position > 30) ||
                      (scenario == MODE_FOREIGN && position > 15) ||
                      scenario == MODE_NAK_ONLY || scenario == MODE_SWITCH || scenario == CLEAR_DROP;
        /* A failed high pair cannot authorize clearing a low value of 1. */
        if (mode_readback == 1 && ((sample && position > 20) ||
            (scenario == MODE_FOREIGN && position > 10) ||
            (scenario == PULSE_PMU && position >= 8) ||
            (scenario == PULSE_PIN && position >= 33 && position <= 42)))
            unsafe = true;
        assert(ret < 0 && !reports && errors && bit10_blocked == unsafe);
        assert(raised == !no_high && !!lowered == !!raised && reset_high == (scenario == LOW_STUCK));
        if (sample || scenario == MODE_FOREIGN) {
            unsigned phase = (position - 1) / (sample ? 10 : 5);
            unsigned n = (position - 1) % 10 + 1;
            assert(phase_reads[phase] == (!sample ? 10 :
                   n + (scenario == LINK_DRIFT && n <= 5 ? 5 : 0)));
            assert(mode_sets == (phase >= 2));
            assert(mode_clears == ((phase == 2 && mode_readback == 0x11) || phase == 4));
        }
        assert(logged("ELBI mode requested=11") == !!mode_sets);
        if (mode_sets) {
            assert(logged("clear_requested=1") == !!mode_clears);
            assert(logged("clear_requested=0") == !mode_clears);
        }
        if (sample && position > 20) {
            const char *labels[] = {"changed", "low", "final"};
            unsigned bad = (position - 21) / 10;
            char expected[96];
            snprintf(expected, sizeof(expected), "ELBI mode %s pair error=%d", labels[bad],
                     scenario == LINK_IO ? -EIO : -EAGAIN);
            assert(logged(expected));
            snprintf(expected, sizeof(expected), "ELBI mode %s 03bc=", labels[bad]);
            assert(!logged(expected));
            if (bad == 1) assert(logged("ELBI mode final not sampled"));
        }
        if (scenario == MODE_NAK_ONLY || scenario == MODE_SWITCH) {
            assert(mode_sets && !mode_clears && mode_word);
            if (scenario == MODE_NAK_ONLY) assert(logged("low 03bc=00000010"));
            else assert(mode_word == (mode_readback ^ 0x10));
            assert(logged("ELBI mode final not sampled"));
        }
        if (scenario == CLEAR_DROP) {
            assert(mode_clears && mode_word == mode_readback);
            assert(logged(mode_readback == 1 ? "ELBI mode final 03bc=00000001" :
                                               "ELBI mode final 03bc=00000011"));
        }
        if (scenario == LOW_STUCK) assert(logged("ELBI mode low not sampled"));
        if (scenario == MODE_DROP) assert(mode_sets && !mode_clears);
        if (unsafe) {
            assert(!strcmp(hold_order, "LXG") && !down_writes && !restore_writes);
            assert(clears == 1 && pmu.value == 0xc0);
            return;
        }
    }
    assert(!mode_word && !strcmp(hold_order, "LXGgxl") && !nak && settle == 1);
    assert(!level && gate == 0x10140 && down_writes == 10 && restore_writes == 1);
    assert(requests == 1 && clears == 1 && pmu.value == 0xc0 && latch == 0x400);
}
#endif
