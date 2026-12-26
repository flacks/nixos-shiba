// SPDX-License-Identifier: GPL-2.0-only
/* Independent bridge and ATU state during the live configuration test.
 * Only region 0 and endpoint configuration space may carry traffic.
 */
static u32 bridge_mem, region[2][7] = {{[4] = 0xfff}, {[4] = 0xfff}};
static unsigned layout_steps, reads_while_enabled, cancels;
static const u32 live_window[] = {
    0, 0x80000000, 0x60000000, 0, 0x605fffff, 0x60000000, 0
};

#ifdef HOST_DECODE
#include "decode-model.h"
#endif

static bool layout_read(void *p, u32 *word)
{
    if (p == bridge_page + 0x8bc / 4) {
        *word = 0;
        return true;
    }
    for (unsigned i = 0; i < 4; i++)
        if (p == bridge_page + 8 + i) {
            *word = !i ? bridge_mem : i == 1 ? 0x10001 : 0;
            return true;
        }
    for (unsigned j = 0; j < 2; j++)
        for (unsigned i = 0; i < 7; i++)
            if (p == outbound_page + (j + 1) * 128 + i) {
                *word = region[j][i];
                return true;
            }
    return false;
}

static void check_layout(void)
{
    if (region[0][1]) {
        assert(layout_steps == 5 && assign_writes == 3 && bridge_mem == 0x60506000);
        assert(!memcmp(region[0], live_window, sizeof(live_window)));
        assert(!region[1][1]);
        reads_while_enabled++;
#ifdef HOST_DECODE
        if (id_case == ID_OK) {
            assert(assign_checks >= 5 && assign_checks <= 9);
            assert(command_writes == assign_checks - 5);
        }
#else
        assert(assign_checks == 5 && reads_while_enabled <= 8);
#endif
    } else if (id_case == ID_OK) {
        assert(!bridge_mem && (layout_steps == 0 || layout_steps == 10));
        assert(assign_checks <= 4 || reads_while_enabled == ASSIGN_READS - 80);
    }
}

static bool layout_write(void *p, u32 value)
{
    /* Use 7 for Type 1 memory and 0-6 for region 1 dwords. */
    static const unsigned order[] = {7, 2, 4, 5, 1, 1, 5, 4, 2, 7};
    unsigned i = 7;
    u32 *field = &bridge_mem;
    if (p != bridge_page + 8) {
        for (i = 0; i < 7; i++)
            if (p == outbound_page + 128 + i) break;
        if (i == 7) return false;
        assert(i == 1 || i == 2 || i == 4 || i == 5);
        field = region[0] + i;
    }
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    assert(id_writes == 6 && !id_undos && assign_writes == 3);
#ifdef HOST_DECODE
    if (command_writes && i != 1)
        assert(bridge_cmd == 0x100000 && cmdstat == 0x100000);
#endif
    assert(layout_steps < 11 && (i == 1 || !region[0][1]));
    if (id_case == ID_OK) assert(layout_steps < ARRAY_SIZE(order) && i == order[layout_steps]);
    layout_steps++;
    u32 target = i == 7 ? 0x60506000 : live_window[i];
    u32 idle = i == 4 ? 0xfff : 0;
    assert(value == target || value == idle);
    assert(*field == idle || *field == target);
    if (value == target) {
        assert(*field == idle && cmdstat == 0x100000);
        assert(device_bars[0] == assigned[0] && device_bars[2] == assigned[1] &&
               device_bars[4] == assigned[2]);
        assert(i == 7 || bridge_mem == 0x60506000);
    }
    if (i == 1 && !value) {
        cancels++;
        if (id_case == LAYOUT_STUCK) return true;
    }
    if (id_case == LAYOUT_DROP && layout_steps == position) return true;
    *field = value;
    if (id_case == LAYOUT_FOREIGN && layout_steps == position) *field ^= 0x10000;
    if (i == 1 && value) {
        if (id_case == LAYOUT_STUCK && position == 2) *field |= 1;
        if (id_case == LAYOUT_OTHER) region[1][1] = 0x80000000;
        if (id_case == LAYOUT_ENDPOINT) cmdstat |= 2;
    }
    return true;
}

static void layout_result(bool uncertain)
{
    if (id_case == LAYOUT_STUCK || id_case == LAYOUT_OTHER) {
        assert(uncertain && assign_writes == 3 && bridge_mem == 0x60506000);
        if (id_case == LAYOUT_OTHER)
            assert(!region[0][1] && cancels == 2 && region[1][1]);
        else
            assert(region[0][1] && cancels == (position == 1 ? 2U : 0U));
        return;
    }
    if (id_case == LAYOUT_FOREIGN) {
        assert(!uncertain && !cancels && !region[0][1] && assign_writes == 6);
        assert(!memcmp(device_bars, reset_bars, sizeof(reset_bars)));
        unsigned i = position == 2 ? 2 : position == 3 ? 4 : 5;
        assert(position == 1 ? bridge_mem == (0x60506000 ^ 0x10000) :
               region[0][i] == (live_window[i] ^ 0x10000));
        return;
    }
    if (id_case == LAYOUT_ENDPOINT) assert(!uncertain && assign_writes == 3 && cmdstat == 0x100002);
    if (id_case == LAYOUT_DROP) assert(layout_steps >= position && (position != 5 || cancels));
    if (id_case == ID_OK) {
        assert(id_reads == LOCAL_READS && id_guards == LOCAL_GUARDS);
        assert(layout_steps == 10 && reads_while_enabled == ASSIGN_READS - 80 && cancels == 1);
    }
    assert(!bridge_mem);
    for (unsigned i = 0; i < 7; i++)
        assert(region[0][i] == (i == 4 ? 0xfffU : 0U));
}
