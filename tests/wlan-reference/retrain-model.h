// SPDX-License-Identifier: GPL-2.0-only
/* The poll loop must use only these local registers, even on a timeout. */
static bool rl_started, rl_polling, rl_settled;
static unsigned rl_index, rl_polls;
static u32 rl_status;

static bool rl_gen3(void)
{
    return (id_case == ID_OK && position >= 5) || id_case == RL_EP ||
           (id_case == RL_DRIFT && position > 32);
}

static void rl_start(void)
{
    unsigned step = CFG_READS + 38;

    assert(!rl_started && !rl_polling && !rl_settled);
    assert(ccc_writes == 2 && ccc_root == 0x40 && ccc_ep == 0x40);
    assert(ctl_reads == 35 && id_reads == 150 + 32 * step && id_guards == 10 + 2 * step);
    rl_started = rl_polling = true;
}

static u32 rl_read(void *p)
{
    void *const order[] = {
        bridge_page + 32, apb + 0x2c8, apb + 0x54, apb + 0x2e8,
        bridge_page + 1, bridge_page + 3, bridge_page + 6, bridge_page + 15,
        outbound_page + 1, outbound_page + 129, outbound_page + 257,
    };
    static const u32 values[] = {0, 0, 1, 0, 0x100000, 0x10000, 0x10100, 0x1ff, 0x80000000, 0, 0};
    assert(rl_index < ARRAY_SIZE(order) && p == order[rl_index]);
    unsigned i = rl_index++;
    if (!i) assert(++rl_polls <= 4800);
    if (id_case == RL_IO && rl_index == position) {
        if (i >= 2) rl_polling = false;
        return ~0U;
    }
    if (i >= 2) return values[i];

    /* Model a skipped request, a persistent mismatch or a stuck LT.
     * Even a matching control pair does not imply link readiness.
     */
    if (id_case == RL_TIMEOUT) {
        const u32 status[] = {0, 0x30110040, 0x38110040, 0x70110040, 0x70120040,
                             0x70110060, 0x50110040, 0x70110040, 0x30110040,
                             0x70230040, 0x30130040};
        if (i) return position == 3 || position == 7 ? 0x0d : 0x11;
        rl_status = status[position] & 0x40000000;
        return status[position];
    }
    if (id_case == RL_BAD) {
        if (i) return 0x11;
        return position == 1 ? 0xffff0040 : 0x30110000;
    }
    if (id_case == ID_OK && (position == 2 || position == 6))
        rl_status = 0x40000000; /* Missed the pulse, witnessed new LBMS. */
    else if (id_case == ID_OK && position == 4 && rl_polls == 1)
        return i ? 0x11 : 0x30110040;
    else if (rl_polls == 1 || (id_case == ID_OK && position == 4 && rl_polls == 2))
        return i ? 0x0d : 0x38110040;
    else if (id_case != ID_OK || position != 1)
        rl_status = 0x40000000;
    if (rl_gen3()) {
        rl_status |= 0x00020000;
        return i ? 0x038d8a91 : 0x70130040;
    }
    return i ? 0x11 : 0x30110040 | rl_status;
}

static int rl_guard(void)
{
    assert(rl_index == 2);
    if (id_case == RL_PMU && rl_polls == position) {
        rl_polling = false;
        return -EIO;
    }
    if ((id_case == RL_IO && position <= 2) || id_case == RL_BAD)
        rl_polling = false;
    return 0;
}

static void rl_delay(unsigned min, unsigned max)
{
    assert(rl_polling && rl_index == 11 && ctl_reads == 35);
    if (min == 100000) {
        assert(id_case != RL_TIMEOUT && max == 101000 && !rl_settled);
        rl_settled = true;
        rl_polling = false;
    } else {
        assert(min == 10 && max == 20);
        now_ns += id_case == RL_TIMEOUT && position == 8 ? 0 : 20000000;
        rl_index = 0;
    }
}

static void rl_result(bool uncertain)
{
    /* Losing the power guard exactly when LBMS first appears means the
     * new status cannot be accepted, even for a local restore.
     */
    bool lost = id_case == RL_PMU && position == 2;
    assert(uncertain == lost && ccc_root == (lost ? 0x40U : 0));
    assert(rl_started && ccc_ep == 0x40 && ccc_writes == (lost ? 2U : 3U));
    assert(ctl_reads == (id_case == RL_EP ? 37U : 35U) && id_undos == 6);
    assert(rl_settled == (id_case == RL_DRIFT || id_case == RL_EP));
    if (id_case == RL_TIMEOUT) assert(rl_polls == (position == 8 ? 4800U : 6U));
    if (id_case == RL_PMU) assert(rl_polls == position);
}
