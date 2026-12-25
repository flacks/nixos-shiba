// SPDX-License-Identifier: GPL-2.0-only
/* Six 32-bit words implementing three synthetic 64-bit memory BARs.
 * Count the mask read and immediate restoration as one guarded step.
 */
static const u32 saved[] = {4, 0, 4, 0, 12, 0};
static const u32 masks[] = {0xffff8004, ~0U, 0xffe00004, 0xff, 0xff00000c, ~0U};
static unsigned bar_writes, bar_reads;
static bool probing;

static void bar_write(unsigned i, u32 v)
{
    unsigned index = bar_writes / 2;
    assert(index < ARRAY_SIZE(masks) && i == index + 4);
    assert(id_transactions == CFG_READS && id_writes == 6 && !id_undos);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    assert(id_reads == 150 + 32 * (CFG_READS + index * 4 + 2));
    assert(id_guards == 10 + 2 * (CFG_READS + index * 4 + 2));
    assert(bar_reads == index * 5 + 2 + bar_writes % 2);
    assert(v == (bar_writes % 2 ? saved[index] : ~0U));
    bar_writes++;
    if (id_case != BAR_DROP || position != bar_writes)
        probing = v == ~0U;
}
static u32 bar_read(unsigned i)
{
    unsigned index = bar_reads / 5;
    unsigned step = bar_reads % 5;
    unsigned guarded = bar_reads < 30 ? index * 4 + step - (step > 2) : bar_reads - 6;
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    assert(id_reads == 150 + 32 * (CFG_READS + guarded));
    assert(id_guards == 10 + 2 * (CFG_READS + guarded));
    assert(bar_reads < 37);
    bar_reads++;
    if (bar_reads <= 30) {
        assert(bar_writes == index * 2 + (step >= 2) + (step >= 3));
        assert(i == (step == 1 || step == 4 ? 1 : index + 4));
        if (step == 2 && id_case == BAR_BAD && index + 1 == position) {
            static const u32 bad[] = {~0U, 2, 0xffef0004, 5, 0xff000004, 0xfffffffe};
            return bad[index];
        }
    } else {
        assert(bar_writes == 12 && !probing);
        assert(i == (bar_reads == 37 ? 1 : bar_reads - 27));
    }
    if (id_case == BAR_DRIFT && bar_reads == position)
        return i == 1 ? 0x100004 : saved[i-4] ^ 0x10000;
    return i == 1 ? 0x100000 : probing ? masks[i-4] : saved[i-4];
}
static void bar_result(void)
{
    assert(!(bar_writes % 2));
    if (id_case == ID_OK)
        assert(bar_writes == 12 && bar_reads == 37);
    else if (id_case == BAR_DROP) {
        assert(bar_writes == position + position % 2);
        assert(bar_reads == (position-1)/2 * 5 + (position % 2 ? 5 : 4));
    } else if (id_case == BAR_BAD) {
        assert(bar_writes == 2 * position && bar_reads == 5 * position);
    } else if (id_case == BAR_DRIFT) {
        unsigned step = (position - 1) % 5;
        assert(bar_writes == (position > 30 ? 12 : 2 * ((position-1)/5 + (step >= 2))));
        assert(bar_reads == (position <= 30 && step == 2 ? position + 2 : position));
    } else if (id_case >= ID_EMPTY) {
        assert(!bar_writes && !bar_reads);
    }
    assert(!probing || (id_case == BAR_DROP && !(position % 2)));
}
