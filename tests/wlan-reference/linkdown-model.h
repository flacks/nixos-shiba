// SPDX-License-Identifier: GPL-2.0-only
/* Check the extra high and low pairs independently of the driver's trace. */
static void check_mode(int ret)
{
    if (scenario == IDLE_MODE) {
        assert(ret == -EBUSY && !requests && !sets && !raised && !reports);
        return;
    }
    assert(requests == 1 && clears == 1 && pmu.value == 0xc0 && latch == 0x400);
    if (mode_success()) {
        const char *labels[] = {"before", "high", "changed", "selected", "reset", "low", "restored"};
        assert(!ret && !errors && reports == 14 && !reset_high);
        assert(mode_sets == 1 && mode_clears == (scenario != AUTO_CLEAR));
        assert(selections == 1 && deselections == (scenario == CLEAN_SET));
        assert(ltssm == 18 && active_checks == 18 && link_reads == 70 && link_gaps == 7);
        assert(!strcmp(info[1], "PERST levels=0/1/1/0 ltssm=0 checks=18 delay_us=15000-17000\n"));
        for (unsigned i = 0; i < ARRAY_SIZE(labels); i++) {
            unsigned mode = i >= 2 && i <= 5 && (i < 4 || scenario != AUTO_CLEAR);
            unsigned sel = i == 3 || (i == 4 && scenario == CLEAN_SET) ? 2 : 0;
            char expected[192];
            snprintf(expected, sizeof(expected),
                     "ELBI %s 03bc=%08x 03a0=%08x 0074=00000000 "
                     "03a8=00000577 0474=00000000 samples=2\n", labels[i], mode, sel);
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
                      (scenario == PULSE_PMU && ((position >= 8 && position <= 9) || position >= 12)) ||
                      (scenario == PULSE_PIN && ((position >= 33 && position <= 42) || position >= 54));
        assert(ret < 0 && errors && !reports && reset_high == (scenario == LOW_STUCK));
        assert(raised == !no_high && !!lowered == !!raised);
        if (sample || scenario == MODE_FOREIGN) {
            unsigned phase = (position - 1) / (sample ? 10 : 5);
            unsigned n = (position - 1) % 10 + 1;
            unsafe = phase == 2 || phase >= 4;
            assert(phase_reads[phase] == (!sample ? 10 :
                   n + (scenario == LINK_DRIFT && n <= 5 ? 5 : 0)));
            assert(mode_sets == (phase >= 2) && selections == (phase >= 3));
            assert(deselections == (phase == 3 || phase >= 5));
            assert(mode_clears == (phase == 3 || phase == 6));
            if (sample && phase >= 2) {
                const char *labels[] = {"changed", "selected", "reset", "low", "final"};
                char expected[96];
                snprintf(expected, sizeof(expected), "ELBI mode %s pair error=%d",
                         labels[phase-2], scenario == LINK_IO ? -EIO : -EAGAIN);
                assert(logged(expected));
                snprintf(expected, sizeof(expected), "ELBI mode %s 03bc=", labels[phase-2]);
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
    assert(!mode_word && !selector && !strcmp(hold_order, "LXGgxl") && !nak && settle == 1);
    assert(!level && gate == 0x10140 && down_writes == 10 && restore_writes == 1);
}
