// SPDX-License-Identifier: GPL-2.0-only
/* Check the extra high and low pairs independently of the driver's trace. */
static void check_mode(int ret)
{
    const unsigned reset = RESET_PAIR;
    const char *labels[] = {"before", "high", "changed", "selected",
#ifdef HOST_PENDING
                            "pending",
#ifdef HOST_QCH
                            "qch",
#ifdef HOST_MNAK
                            "mnak", "mreset",
#endif
                            "qreset",
#endif
                            "held",
#endif
                            "reset", "low", "restored"};
    assert(ARRAY_SIZE(labels) == MODE_PAIRS);
    if (scenario == IDLE_MODE) {
        assert(ret == -EBUSY && !requests && !sets && !raised && !reports);
        return;
    }
    assert(requests == 1 && clears == 1 && pmu.value == 0xc0 && latch == 0x400);
    if (mode_success()) {
        unsigned checks = mnak_test ? 30 : qch_test ? 26 : transferring ? 22 : 18;
        bool manual = scenario != SELECT_RESET && scenario != AUTO_CLEAR;
        bool keep_qch = scenario == CLEAN_SET;
#ifdef HOST_MNAK
        keep_qch |= scenario == MNAK_RESET;
        assert(mnak_sets == 1 && mnak_clears == (scenario == CLEAN_SET));
#endif
        bool keep_pending = keep_qch;
#ifdef HOST_QCH
        keep_pending |= scenario == QCH_RESET;
        assert(qch_sets == 1 && qch_restores == keep_qch);
#endif
        assert(!ret && !errors && reports == 7 + ARRAY_SIZE(labels) && !reset_high);
        assert(mode_sets == 1 && mode_clears == (scenario != AUTO_CLEAR));
        assert(selections == 1 && deselections == manual);
#ifdef HOST_PENDING
        assert(pending_sets == 1 && pending_clears == keep_pending);
#endif
        assert(ltssm == checks && active_checks == checks);
        assert(link_reads == 10 * ARRAY_SIZE(labels) && link_gaps == ARRAY_SIZE(labels));
        char expected[192];
        snprintf(expected, sizeof(expected),
                 "PERST levels=0/1/1/0 ltssm=0 checks=%u delay_us=15000-17000\n", checks);
        assert(!strcmp(info[1], expected));
        for (unsigned i = 0; i < ARRAY_SIZE(labels); i++) {
            unsigned mode = i >= 2 && i <= reset+1 && (i < FIRST_LOW || scenario != AUTO_CLEAR);
            unsigned sel = i >= 3 && i <= reset && (i < FIRST_LOW || manual) ? 2 : 0;
            unsigned pending = transferring && i >= 4 && i < reset && (i < FIRST_LOW || keep_pending);
            unsigned qch = qch_test && i >= 5 && i < HELD_PAIR && (i < FIRST_LOW || keep_qch) ? 0 : 0x577;
            unsigned mnak = mnak_test && (i == 6 || (i == 7 && scenario == CLEAN_SET));
            snprintf(expected, sizeof(expected),
                     "ELBI %s 03bc=%08x 03a0=%08x 0074=%08x "
                     "03a8=%08x 0474=%08x samples=2\n", labels[i], mode, sel, pending, qch, mnak);
#ifdef HOST_LINK_STATE
            size_t n = strlen(expected) - 1;
            snprintf(expected + n, sizeof(expected) - n, " 02e8=%x 02c8=%02x\n", i % 4, 0x23 + i);
#endif
            assert(!strcmp(info[2+i], expected));
        }
    } else {
        bool sample = scenario == LINK_IO || scenario == LINK_DRIFT;
        bool no_high = (scenario == PULSE_PIN && position <= 12) ||
                       ((scenario == PULSE_PMU || scenario == LTSSM_ON ||
                         scenario == LTSSM_IO) && position <= 3) ||
                       (sample && position <= 10) || (scenario == MODE_FOREIGN && position <= 5);
        /* A bad mode pair forbids clearing the exit bit. A bad selector
         * pair while high still allows rollback from a verified low pair. */
        bool unsafe = scenario == LOW_STUCK || scenario == LTSSM_ON || scenario == LTSSM_IO ||
                      scenario == LOST_LOW || scenario == MODE_NAK_ONLY || scenario == MODE_SWITCH ||
                      scenario == CLEAR_DROP || scenario == SELECT_FSM || scenario == DESELECT_DROP ||
                      scenario == RESET_MODE_LOST || scenario == DESELECT_MODE_LOST ||
                      scenario == RESET_FOREIGN ||
                      (scenario == PULSE_PMU && ((position >= 8 && position <= 9) ||
                                                 position > HIGH_CHECKS)) ||
                      (scenario == PULSE_PIN && ((position >= 33 && position <= 42) ||
                                                 position >= 14 + 10 * FIRST_LOW));
#ifdef HOST_MNAK
        if (scenario >= MNAK_FOREIGN) {
            unsafe = true;
            assert(mnak_sets && !qch_restores && !pending_clears && !deselections && !mode_clears);
            assert(mnak_clears == (scenario >= MNAK_STUCK));
        }
        if (scenario == MNAK_DROP)
            assert(mnak_sets && !mnak_clears && qch_restores && pending_clears && deselections && mode_clears);
        assert(logged("ELBI mnak requested=1") == !!mnak_sets);
        if (mnak_sets)
            assert(logged(mnak_clears ? "mnak requested=1 clear_requested=1" :
                                        "mnak requested=1 clear_requested=0"));
#endif
#ifdef HOST_QCH
        if (scenario >= QCH_FOREIGN && scenario <= QCH_RESERVED) {
            unsafe = true;
            assert(qch_sets && !pending_clears && !deselections && !mode_clears);
            assert(qch_restores == (scenario == QCH_STUCK || scenario == QCH_RESTORE_PENDING_LOST ||
                   scenario == QCH_RESTORE_SELECTOR_LOST || scenario == QCH_RESTORE_MODE_LOST));
        }
        if (scenario == QCH_DROP)
            assert(qch_sets && !qch_restores && pending_clears && deselections && mode_clears);
        assert(logged("ELBI qch requested=0") == !!qch_sets);
        if (qch_sets)
            assert(logged(qch_restores ? "qch requested=0 restore_requested=1" :
                                         "qch requested=0 restore_requested=0"));
#endif
#ifdef HOST_PENDING
        if (scenario >= PENDING_FOREIGN && scenario <= CLEAR_MODE_LOST) {
            unsafe = true;
            assert(pending_sets && !deselections && !mode_clears);
            assert(pending_clears == (scenario != PENDING_FOREIGN && scenario != PENDING_SELECTOR_LOST));
        }
        if (scenario == PENDING_DROP)
            assert(pending_sets && !pending_clears && deselections && mode_clears);
        assert(logged("ELBI pending requested=1") == !!pending_sets);
        if (pending_sets)
            assert(logged(pending_clears ? "pending requested=1 clear_requested=1" :
                                            "pending requested=1 clear_requested=0"));
#endif
        assert(ret < 0 && errors && !reports && reset_high == (scenario == LOW_STUCK));
        assert(raised == !no_high && !!lowered == !!raised);
        if (sample || scenario == MODE_FOREIGN) {
            unsigned phase = (position - 1) / (sample ? 10 : 5);
            unsigned n = (position - 1) % 10 + 1;
            bool high_rollback = phase >= 3 && phase < FIRST_LOW;
            unsafe = phase == 2 || phase >= FIRST_LOW;
            assert(phase_reads[phase] == (!sample ? 10 :
                   n + (scenario == LINK_DRIFT && n <= 5 ? 5 : 0)));
            assert(mode_sets == (phase >= 2) && selections == (phase >= 3));
#ifdef HOST_PENDING
            assert(pending_sets == (phase >= 4));
            assert(pending_clears == ((high_rollback && phase >= 4) || phase >= reset));
#endif
#ifdef HOST_QCH
            assert(qch_sets == (phase >= 5));
            assert(qch_restores == ((high_rollback && phase >= 5) || phase >= HELD_PAIR));
#endif
#ifdef HOST_MNAK
            assert(mnak_sets == (phase >= 6));
            assert(mnak_clears == (phase == 6 || phase >= QRESET_PAIR));
#endif
            assert(deselections == (high_rollback || phase > reset));
            assert(mode_clears == (high_rollback || phase == reset+2));
            if (sample && phase >= 2) {
                const char *label = phase == reset+2 ? "final" : labels[phase];
                char expected[96];
                snprintf(expected, sizeof(expected), "ELBI mode %s pair error=%d",
                         label, scenario == LINK_IO ? -EIO : -EAGAIN);
                assert(logged(expected));
                snprintf(expected, sizeof(expected), "ELBI mode %s 03bc=", label);
                assert(!logged(expected));
            }
        }
        assert(bit10_blocked == unsafe);
        assert(logged("ELBI linkdown requested=2") == !!selections);
        assert(logged("ELBI mode requested=11") == !!mode_sets);
        if (selections)
            assert(logged(deselections ? "linkdown requested=2 clear_requested=1" :
                                         "linkdown requested=2 clear_requested=0"));
        if (mode_sets)
            assert(logged(mode_clears ? "mode requested=11 clear_requested=1" :
                                        "mode requested=11 clear_requested=0"));
        if (scenario == MODE_FULL) assert(!selections && mode_clears);
        if (scenario == SELECT_DROP) assert(selections && !deselections && mode_clears);
        if (scenario == SELECT_FSM || scenario == MODE_SWITCH || scenario == RESET_FOREIGN ||
            scenario == RESET_MODE_LOST || scenario == LOW_STUCK)
            assert(selections && !deselections && !mode_clears && logged("ELBI mode low not sampled"));
        if (scenario == DESELECT_DROP || scenario == DESELECT_MODE_LOST)
            assert(deselections && !mode_clears && logged("ELBI mode final not sampled"));
        if (scenario == CLEAR_DROP) assert(deselections && mode_clears && mode_word == 1);
        if (unsafe) {
            assert(!strcmp(hold_order, "LXG") && !down_writes && !restore_writes);
            return;
        }
    }
    assert(!mode_word && !selector && !pending_word && qch_word == 0x577 && !mnak_word);
    assert(!strcmp(hold_order, "LXGgxl") && !nak && settle == 1);
    assert(!level && gate == 0x10140 && down_writes == 10 && restore_writes == 1);
}
