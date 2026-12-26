// SPDX-License-Identifier: GPL-2.0-only
/* The measured endpoint. Only low dwords can be assigned. Keep the
 * device state independent of the driver's expected register image.
 */
static const u32 reset_bars[] = {4, 0, 4, 0, 12, 0};
static const u32 assigned[] = {0x60400004, 0x60000004, 0x6050000c};
static u32 device_bars[] = {4, 0, 4, 0, 12, 0};
static u32 cmdstat = 0x00100000;
static unsigned assign_reads, assign_writes, assign_checks, next_word;
static bool can_write, injected;
#ifdef HOST_LAYOUT
#ifdef HOST_DECODE
#define ASSIGN_READS 120
#else
#define ASSIGN_READS 88
#endif
static void check_layout(void);
#else
#define ASSIGN_READS 80
#endif

static void check_route(void)
{
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    assert(id_transactions == CFG_READS && id_writes == 6 && !id_undos);
#ifdef HOST_LAYOUT
    check_layout();
#else
    if (id_case != ID_READ && id_case != ID_PMU) {
        unsigned checked = CFG_READS + assign_checks + assign_reads;
        assert(id_reads == 150 + 32 * checked);
        assert(id_guards == 10 + 2 * checked);
    }
#endif
}

static u32 assign_read(unsigned i)
{
    static const unsigned order[] = {0, 4, 5, 6, 7, 8, 9, 1};
    static const unsigned stale_at[] = {ASSIGN_READS - 42, ASSIGN_READS - 28, ASSIGN_READS - 14};

    if (i == 0) {
        assign_checks++;
        next_word = 0;
    }
    check_route();
    assert(next_word < ARRAY_SIZE(order) && order[next_word++] == i);
    can_write = i == 1;
    assign_reads++;
    u32 word = i == 0 ? 0x444414e4 : i == 1 ? cmdstat : device_bars[i - 4];
#ifdef HOST_DECODE
    if (id_case == DECODE_STALE && position == 1 && assign_reads == 64) {
        assert(i == 1 && word == 0x100002);
        injected = true;
        return 0x100000;
    }
#endif
    if (id_case == ASSIGN_READ && assign_reads == position)
        return ~0U;
    if (id_case == ASSIGN_DRIFT && assign_reads == position)
        return word ^ (i == 1 ? 4U : 0x10000U);
    if (id_case == ASSIGN_STALE && assign_reads == stale_at[position-1]) {
        assert(i == 10 - 2 * position && word == assigned[(i - 4) / 2]);
        injected = true;
        return reset_bars[i - 4];
    }
    return word;
}

static void assign_write(unsigned i, u32 value)
{
    static const unsigned order[] = {4, 6, 8, 8, 6, 4};
    unsigned j = i - 4;

    check_route();
    assert(can_write && cmdstat == 0x00100000);
    can_write = false;
    assert(j < ARRAY_SIZE(device_bars) && !(j % 2) && !device_bars[j + 1]);
    bool undo = value == reset_bars[j];
    assert(value == (undo ? reset_bars[j] : assigned[j / 2]));
    assert(device_bars[j] == (undo ? assigned[j / 2] : reset_bars[j]));
    if (id_case == ID_OK) {
        assert(assign_writes < ARRAY_SIZE(order) && order[assign_writes] == i);
        assert(assign_checks == (undo ? 2 * assign_writes - 1 + (ASSIGN_READS - 80) / 8 : assign_writes + 1));
    }
    assert(++assign_writes <= 7);
    if (id_case == ASSIGN_DROP && assign_writes == position)
        return;
    if (id_case == ASSIGN_STUCK && undo && j == 2 * (position - 1))
        return;
    device_bars[j] = value;
    if (!undo && assign_writes == position) {
        if (id_case == ASSIGN_FOREIGN) device_bars[j] ^= 0x1000000;
        if (id_case == ASSIGN_HIGH) device_bars[j + 1] = 1;
        if (id_case == ASSIGN_COMMAND) cmdstat |= 1U << (position - 1);
    }
}

static void assign_result(void)
{
    if (id_case == ASSIGN_COMMAND || id_case == ASSIGN_FOREIGN || id_case == ASSIGN_HIGH) {
        assert(assign_writes == position);
        return;
    }
    if (id_case == ASSIGN_STUCK) {
        assert(assign_writes == 3 + (3 - position) + 2);
        assert(device_bars[2 * (position - 1)] == assigned[position - 1]);
        return;
    }
    assert(!memcmp(device_bars, reset_bars, sizeof(reset_bars)));
    if (id_case == ID_OK)
        assert(assign_writes == 6 && assign_reads == ASSIGN_READS && assign_checks == ASSIGN_READS / 8);
    if (id_case == ASSIGN_DROP)
        assert(assign_writes == (position <= 3 ? 2 * position - 1 : 7));
    if (id_case == ASSIGN_STALE)
        assert(injected && assign_writes == 6);
    if (id_case == ASSIGN_READ || id_case == ASSIGN_DRIFT)
        assert(assign_reads >= position);
    if (id_case >= ID_EMPTY && id_case < ASSIGN_DROP)
        assert(!assign_writes && !assign_reads);
}
