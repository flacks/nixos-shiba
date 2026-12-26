// SPDX-License-Identifier: GPL-2.0-only
/* Check the router and optional EROM1 page on the same live link.
 * Keep all hardware state between layouts. */
static bool core_page;
static u32 target_page(void)
{
    return core_page ? 0x18007000U : 0x18006000U;
}
static unsigned router_idle, router_switches, router_checks, router_loads;

#ifdef HOST_EROM2_CORES
static u32 iface_word(unsigned word)
{
    if (word == 110) {
        static const u32 toggles[] = {8, 1 << 20, 1 << 24, 1 << 26, 1 << 27, 1 << 28};
        if (id_case == CORE_TAIL) return 0x08000110 ^ toggles[position-1];
        return id_case == CORE_ROUTE ? 0x28000110 : 0x08000110;
    }
    return word;
}
#elif defined(HOST_EROM2)
/* Exercise both limit words on success and drift. Keep the fault sweep
 * on a plain counter so it must reject all ones even at those offsets. */
static u32 iface_word(unsigned word)
{
    static const u32 end[] = {0x610001c0, 0x08000013, 0x20, 0x80000000, ~0U, ~0U};
    return word >= 19 && word <= 24 ? end[word - 19] : word;
}
#endif

static void router_off(void)
{
    assert(chip_switches == 2 && chip_loads == 1 && chip_checks == 12 && erom_loads == 2);
    assert(chip_mapped && chip_claimed && !bridge_mem && !region[0][1] && !region[1][1]);
    assert(cmdstat == 0x100000 && bridge_cmd == 0x100000);
    assert(!memcmp(device_bars, reset_bars, sizeof(reset_bars)));
    assert(assign_reads == 120 && assign_writes == 6 && assign_checks == 15);
    assert(command_writes == 4 && layout_steps == 10 && reads_while_enabled == 40 && cancels == 1);
}

static void router_select(u32 v)
{
    router_off();
    assert(router_switches < 2 && router_idle == (router_switches ? 23U : 8U));
    assert(chip_page == (router_switches ? target_page() : 0x18001000U));
    assert(v == (router_switches ? 0x18001000U : target_page()));
    router_switches++;
#ifdef HOST_COREINFO
    if (core_page && id_case == CORE_DROP) return;
#endif
    if (id_case != OOBR_DROP) chip_page = v;
}

static u32 router_read(void)
{
    static const u32 bad[] = {0, ~0U, 0x200000};
    assert(chip_mapped && chip_claimed && chip_page == target_page() && router_switches == 1);
    assert(bridge_cmd == 0x100002 && cmdstat == 0x100002 && command_writes == 2);
    assert(layout_steps == 5 && bridge_mem == 0x60506000 && !region[1][1]);
    assert(!memcmp(region[0], live_window, sizeof(live_window)));
    assert(assign_reads == 56 && assign_writes == 3 && id_bus == 0x10100);
    for (unsigned i = 0; i < 3; i++)
        assert(device_bars[2*i] == assigned[i] && !device_bars[2*i+1]);
    assert(router_loads < (core_page ? CORE_LOADS : ROUTER_LOADS) && router_checks == 3 + router_loads * 3);
    router_loads++;
#ifdef HOST_COREINFO
    if (core_page) {
        unsigned entry = (router_loads - 1) / 4;
        unsigned field = (router_loads - 1) % 2;
#ifdef IFACE_BASE
        if (router_loads > PAIR_LOADS) {
            unsigned word = (router_loads - PAIR_LOADS - 1) / 2;
            if (id_case == CORE_FAULT) {
                if (position == router_loads) return ~0U;
#ifdef HOST_EROM2
                return word;
#endif
            }
            if (id_case == CORE_DRIFT && position == word + PAIR_LOADS / 2 + 1 && !(router_loads % 2))
                return iface_word(word) ^ 1;
            return iface_word(word);
        }
#endif
#if defined(HOST_EROM1) || defined(HOST_EROM2)
        u32 value = field ? 0x4000 + 8 * entry : 0x21000 + entry;
        if (!entry) {
            value = field ? 0x227c : 0x65;
            if (id_case == CORE_FIRST && position == field + 1) return value ^ 1;
        }
#ifdef HOST_EROM2_CORES
        if (entry == 34) {
            value = field ? 0x1430 : 0x1820043b;
            if (id_case == CORE_LAST && position == field + 1) return value ^ 1;
        }
#endif
        if (id_case == CORE_EMPTY && position == entry + 1) return 0;
        if (id_case == CORE_FAULT && position == router_loads) return ~0U;
#else
        u32 value = field ? 0x00003008 : 0x013a5017;
#endif
        if (id_case == CORE_BAD && position == 3) return 0;
        if (id_case == CORE_BAD && router_loads == position) return ~0U;
        if (id_case == CORE_DRIFT && position == 2 * entry + field + 1 &&
            router_loads == 4 * entry + field + 3) return value ^ 0x80000000U;
        return value;
    }
    if (id_case == CORE_CAP) return position == 1 ? 0x17b5214a : 0x17b5216b;
    if (id_case == ID_OK || id_case >= CORE_RECHECK) return 0x17b5214b;
#endif
    if (id_case == OOBR_BAD) return bad[position-1];
    if (id_case == OOBR_DRIFT && router_loads == 2)
        return position == 1 ? 0x200014 : 0x100013;
#ifdef HOST_OOBR_CORES
    if (id_case == ROUTER_CAP) return position == 1 ? 0x17b5214a : 0x17b5216b;
    if (router_loads <= 2) return 0x17b5214b;
    unsigned j = router_loads - 3, entry = j / 4, field = j % 2;
    u32 value = field ? 0x3000 + entry * 8 : 0x11000 + entry;
    if (id_case == ROUTER_EMPTY && position == entry + 1) return 0;
    if (id_case == ROUTER_FAULT && position == j + 1) return ~0U;
    if (id_case == ROUTER_DRIFT && position == 2 * entry + field + 1 && j % 4 >= 2)
        return value ^ 0x80000000U;
    return value;
#else
    return 0x200013;
#endif
}

static u32 router_config(unsigned i)
{
    enum { CMD = 1, WIN = 0x80 / 4, SPROM = 0x88 / 4 };
    static const unsigned idle[] = {0, CMD, WIN, SPROM, CMD, WIN, SPROM, CMD,
                                    CMD, WIN, SPROM, CMD, WIN, SPROM, CMD};
    static const unsigned live[] = {WIN, SPROM, CMD};
    u32 word = !i ? 0x444414e4 : i == CMD ? cmdstat : i == WIN ? chip_page : 0x80080;

#ifdef HOST_COREINFO
    if (!core_page && router_idle == 30 && (id_case == ID_OK || id_case >= CORE_RECHECK)) {
        router_off();
        assert(chip_page == 0x18001000 && router_switches == 2);
        assert(router_loads == 2 && router_checks == 9);
        core_page = true;
        router_idle = router_switches = router_loads = router_checks = 0;
    }
    bool dropped = core_page && id_case == CORE_DROP;
#else
    bool dropped = false;
#endif
    if (router_idle == 15 && id_case != OOBR_DROP && !dropped && !router_checks && command_writes == 4) {
        /* The preceding layout must have been fully restored. Reset only
         * test counters, never the simulated hardware. */
        router_off();
        assert(i == 0 && chip_page == target_page() && router_switches == 1);
        command_writes = layout_steps = reads_while_enabled = cancels = 0;
        assign_reads = assign_writes = assign_checks = next_word = 0;
        can_write = false;
    }
    if (command_writes == 2 && assign_reads == 56 && i) {
        assert(router_checks < (core_page ? 3 + 3 * CORE_LOADS : ROUTER_CHECKS) && router_loads == router_checks / 3);
        assert(i == live[router_checks % 3]);
        router_checks++;
#ifdef HOST_COREINFO
        if (core_page && id_case == CORE_CHECK && router_checks == position)
            return word ^ (i == CMD ? 4U : 0x1000U);
#endif
        if (id_case == OOBR_CHECK && router_checks == position)
            return word ^ (i == CMD ? 4U : 0x1000U);
        return word;
    }
    if (assign_reads < ASSIGN_READS) return assign_read(i);
    router_off();
    assert(router_idle < 38 && i == idle[router_idle % 15]);
    router_idle++;
#ifdef HOST_COREINFO
    if (core_page && id_case == CORE_RECHECK && ((!i && position == 1) || (i == WIN && position == 2)))
        return word ^ 0x1000;
    if (core_page && id_case == CORE_FOREIGN && router_switches == 2 && i == WIN) return 0x18002000;
#endif
    if (id_case == OOBR_RECHECK && ((!i && position == 1) || (i == WIN && position == 2)))
        return word ^ 0x1000;
    if (id_case == OOBR_FOREIGN && router_switches == 2 && i == WIN) return 0x18002000;
    return word;
}

static void router_result(void)
{
    if (id_case != ID_OK && id_case <= OOBR_PTR) {
        assert(!router_idle && !router_switches && !router_loads);
        return;
    }
    router_off();
    assert(chip_page == 0x18001000);
#ifdef HOST_COREINFO
    assert(core_page == (id_case == ID_OK || id_case >= CORE_RECHECK));
    if (core_page) {
        if (id_case == CORE_RECHECK || id_case == CORE_DROP) {
            assert(router_switches == (id_case == CORE_DROP) && !router_checks && !router_loads);
            return;
        }
        assert(router_switches == 2 && router_idle == (id_case == CORE_FOREIGN ? 38U : 30U));
        if (id_case == CORE_CHECK) {
            assert(router_checks == position && router_loads == (position-1)/3);
        } else if (id_case == CORE_ROUTE) {
            assert(injected && router_loads == position && router_checks == position * 3);
        } else {
            unsigned expected = CORE_LOADS;
            if (id_case == CORE_BAD) expected = position == 1 ? 1U : 2U;
            if (id_case == CORE_DRIFT) expected = 4 * ((position - 1) / 2) + 3 + (position - 1) % 2;
#ifdef HOST_EROM2_CORES
            if (id_case == CORE_LAST) expected = PAIR_LOADS;
            if (id_case == CORE_TAIL) expected = CORE_LOADS - 2;
#endif
#ifdef IFACE_BASE
            if (id_case == CORE_DRIFT && position > PAIR_LOADS / 2) expected = 2 * position;
            if (id_case == CORE_FAULT && position > PAIR_LOADS) {
                unsigned n = (position - PAIR_LOADS - 1) / 2;
                char expected_line[144];
                u32 prior = n ? n - 1 : 0;
#ifdef HOST_EROM2_CORES
                if (n == 111) prior = 0x08000110;
#endif
                snprintf(expected_line, sizeof(expected_line),
                         "BAR0 iface all-ones offset=%03x pass=%u prior=%08x/%08x/%08x/%08x\n",
                         IFACE_BASE + 4 * n, 1 + (position - PAIR_LOADS - 1) % 2,
                         n >= 4 ? n - 4 : 0, n >= 3 ? n - 3 : 0,
                         n >= 2 ? n - 2 : 0, prior);
                assert(errors && !strcmp(messages[0], expected_line));
            }
#endif
#if defined(HOST_EROM1) || defined(HOST_EROM2)
            if (id_case == CORE_FIRST) expected = 4;
            if (id_case == CORE_EMPTY) expected = 4 * position - 2;
            if (id_case == CORE_FAULT) expected = position;
#endif
            assert(router_loads == expected);
            assert(router_checks == 3 + 3 * router_loads);
        }
        return;
    }
#endif
    if (id_case == OOBR_RECHECK || id_case == OOBR_DROP) {
        assert(router_switches == (id_case == OOBR_DROP) && !router_checks && !router_loads);
        return;
    }
    assert(router_switches == 2 && router_idle == (id_case == OOBR_FOREIGN ? 38U : 30U));
    if (id_case == OOBR_CHECK) {
        assert(router_checks == position && router_loads == (position-1)/3);
    } else if (id_case == OOBR_ROUTE) {
        assert(injected && router_loads == position && router_checks == position * 3);
    } else {
        unsigned expected = id_case == OOBR_BAD ? 1U : 2U;
#ifdef HOST_OOBR_CORES
        if (id_case == ID_OK || id_case == OOBR_FOREIGN) expected = ROUTER_LOADS;
        if (id_case == ROUTER_DRIFT) expected = 5 + 4 * ((position - 1) / 2) + (position - 1) % 2;
        if (id_case == ROUTER_EMPTY) expected = 4 * position;
        if (id_case == ROUTER_FAULT) expected = position + 2;
#endif
        assert(router_loads == expected);
        assert(router_checks == 3 + 3 * router_loads);
    }
}
