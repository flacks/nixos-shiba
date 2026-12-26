// SPDX-License-Identifier: GPL-2.0-only
/* Combine the page switch with the independently modelled PCI layout. */
static unsigned erom_loads;
static unsigned chip_switches, chip_loads, chip_checks, chip_idle_reads;
static u32 chip_page = 0x18001000;

static void chip_select(u32 v)
{
    assert(chip_mapped && chip_claimed && !bridge_mem && !region[0][1]);
    assert(cmdstat == 0x100000 && bridge_cmd == 0x100000);
    assert(!memcmp(device_bars, reset_bars, sizeof(reset_bars)));
    assert(chip_switches < 2 && v == (chip_switches ? 0x18001000U : 0x18000000U));
    assert(chip_idle_reads == (chip_switches ? 22U : 7U));
    chip_switches++;
    if (id_case != CHIP_DROP) chip_page = v;
}

static void chip_live(void)
{
    assert(chip_mapped && chip_claimed && enabled && chip_page == 0x18000000);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    assert(command_writes == 2 && cmdstat == 0x100002 && bridge_cmd == 0x100002);
    assert(assign_reads == 56 && assign_writes == 3 && layout_steps == 5);
    assert(bridge_mem == 0x60506000 && !region[1][1]);
    assert(!memcmp(region[0], live_window, sizeof(live_window)));
    for (unsigned i = 0; i < 3; i++)
        assert(device_bars[2*i] == assigned[i] && !device_bars[2*i+1]);
}

static u32 chip_read(void)
{
    static const u32 bad[] = {0, ~0U, 0x1ab44398, 0x1ab34399};
    chip_live();
    assert(!chip_loads && chip_checks == 3);
    chip_loads++;
    if (id_case == CHIP_BAD) return bad[position-1];
#ifdef HOST_EROM
    if (id_case == EROM_ID) return position == 1 ? 0x10034398 : 0x60134398;
    return 0x60034398;
#else
    return 0x1ab34398;
#endif
}

#ifdef HOST_EROM
/* Only the router test supplies the measured pointer. Even then the
 * only permitted new window is the independently fixed router page. */
static u32 erom_read(void)
{
    static const u32 bad[] = {
        0, ~0U, 0x18000008, 0x18001008, 0x19000008, 0x18101000, 0x18101004, 0x18101001
    };
    chip_live();
    assert(chip_loads == 1 && erom_loads < 2 && chip_checks == 6 + 3 * erom_loads);
    erom_loads++;
    if (id_case == EROM_BAD) return bad[position-1];
    if (id_case == EROM_DRIFT && erom_loads == 2) return 0x18101080;
#ifdef HOST_OOBR
    if (id_case != OOBR_PTR) return 0x18007118;
#endif
    return 0x18101078;
}
#endif

static u32 chip_config(unsigned i)
{
    /* Configuration dword indices for command, BAR0 window and SPROM. */
    enum { CMD = 1, WIN = 0x80 / 4, SPROM = 0x88 / 4 };
    static const unsigned idle[] = {CMD, WIN, SPROM, CMD, WIN, SPROM, CMD};
    static const unsigned live[] = {WIN, SPROM, CMD};
    u32 word = i == CMD ? cmdstat : i == WIN ? chip_page : 0x80080;

    if (command_writes == 2 && assign_reads == 56 && i) {
        chip_live();
        assert(chip_checks < CHIP_CHECKS && i == live[chip_checks % 3]);
        assert(chip_loads + erom_loads == chip_checks / 3);
        chip_checks++;
        if (id_case == CHIP_CHECK && chip_checks == position)
            return word ^ (i == CMD ? 4U : 0x1000U);
        return word;
    }
    /* Two seven-read selector checks precede assignment. A recheck
     * adds a vendor ID before the seven reads, including on recovery.
     */
    if (chip_idle_reads == 14 && assign_reads < ASSIGN_READS && id_case != CHIP_DROP)
        return assign_read(i);
    assert(!region[0][1] && !bridge_mem && cmdstat == 0x100000 && bridge_cmd == 0x100000);
    if (chip_idle_reads == 14 || (id_case == CHIP_RESTORE && chip_idle_reads == 29)) {
        assert(i == 0);
        chip_idle_reads++;
        return 0x444414e4;
    }
    unsigned ids = (chip_idle_reads >= 15) + (chip_idle_reads >= 30);
    assert(chip_idle_reads < 37 && i == idle[(chip_idle_reads - ids) % ARRAY_SIZE(idle)]);
    chip_idle_reads++;
    if (id_case == CHIP_RESTORE && chip_switches == 2 && i == WIN)
        return 0x18002000;
    return word;
}

static void chip_result(void)
{
    if (id_case == CHIP_DROP) {
        assert(chip_switches == 1 && !chip_loads && !assign_writes);
        return;
    }
    if (id_case == DECODE_STUCK) {
        assert(chip_switches == 1 && chip_loads == 1);
        return;
    }
    assert(chip_switches == 2 && chip_page == 0x18001000 && assign_writes == 6);
    assert(!memcmp(device_bars, reset_bars, sizeof(reset_bars)));
    assert(id_writes == 6 && id_undos == 6 && command_writes == 4);
    if (id_case == CHIP_CHECK) {
        assert(chip_checks == position && chip_loads == (position > 3));
        assert(erom_loads == (position-1)/3 - chip_loads);
    } else if (id_case == CHIP_ROUTE || id_case == CHIP_BAD) {
        assert(!erom_loads && chip_loads == 1 && chip_checks == (id_case == CHIP_ROUTE ? 3U : 6U));
#ifdef HOST_EROM
    } else if (id_case == EROM_ID) {
        assert(!erom_loads && chip_loads == 1 && chip_checks == 6);
    } else if (id_case == EROM_BAD) {
        assert(erom_loads == 1 && chip_checks == 9);
    } else if (id_case == EROM_ROUTE) {
        assert(injected && erom_loads == position && chip_checks == 3 + 3 * position);
#endif
    } else {
        assert(chip_loads == 1 && chip_checks == CHIP_CHECKS);
        assert(erom_loads == CHIP_CHECKS / 3 - 2);
    }
    if (id_case == CHIP_ROUTE) assert(injected);
    if (id_case == ID_OK) assert(chip_idle_reads == 29);
}
