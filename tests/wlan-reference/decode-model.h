// SPDX-License-Identifier: GPL-2.0-only
/* Model 16-bit command writes separately from dword BAR and ATU writes. */
static u32 bridge_cmd = 0x100000;
static unsigned command_writes;

static u32 decode_bridge_read(void)
{
    if (id_case == DECODE_STALE && position == 2 && !injected &&
        command_writes == 2 && assign_reads == 56) {
        assert(bridge_cmd == 0x100002);
        injected = true;
        return 0x100000;
    }
    return bridge_cmd;
}

static void decode_write(u32 value, void *p)
{
    bool root = p == bridge_page + 1;
    u32 *field = root ? &bridge_cmd : &cmdstat;

    assert(root || p == cfg_word + 1);
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    assert(id_writes == 6 && !id_undos && layout_steps == 5 && assign_writes == 3);
    assert(bridge_mem == 0x60506000 && !region[1][1]);
    assert(!memcmp(region[0], live_window, sizeof(live_window)));
    assert(!value || value == 2);
    assert(*field == (value ? 0x100000U : 0x100002U));
    assert(root ? cmdstat == 0x100002 : bridge_cmd == 0x100000);
    if (id_case == ID_OK) {
        assert(root == (command_writes == 1 || command_writes == 2));
        assert(value == (command_writes < 2 ? 2U : 0U));
        assert(assign_reads == 40 + 8 * command_writes);
    }
    assert(++command_writes <= 5);
    if (id_case == DECODE_DROP && command_writes == position) return;
    if (id_case == DECODE_STUCK && !value && position == (root ? 2U : 1U)) return;
    *field = (*field & 0xffff0000U) | value;
    if (id_case == DECODE_FOREIGN && command_writes == position)
        *field |= 4;
}

static bool decode_result(bool uncertain)
{
    if (id_case == DECODE_STUCK || id_case == DECODE_FOREIGN) {
        bool root = position == 2;
        assert(uncertain == root);
        assert(cmdstat == (id_case == DECODE_FOREIGN && !root ? 0x100006U : 0x100002U));
        assert(bridge_cmd == (!root ? 0x100000U :
                              id_case == DECODE_FOREIGN ? 0x100006U : 0x100002U));
        assert(command_writes == (id_case == DECODE_FOREIGN ? position : root ? 4U : 5U));
        assert(cancels && !region[0][1] && bridge_mem == 0x60506000 && assign_writes == 3);
        assert(layout_steps == 5 + cancels);
        return true;
    }
    assert(bridge_cmd == 0x100000);
    if (id_case == ID_OK) assert(command_writes == 4 && reads_while_enabled == 40);
    if (id_case == DECODE_STALE) assert(injected && command_writes == 4);
    if (id_case == DECODE_DROP || id_case == DECODE_STALE) {
        unsigned count = position == 1 ? 1 : position == 2 ? 3 : 5;
        if (id_case == DECODE_DROP) assert(command_writes == count);
        assert(!uncertain && assign_writes == 6 && !memcmp(device_bars, reset_bars, sizeof(reset_bars)));
    }
    if (command_writes) assert(cmdstat == 0x100000);
    return false;
}
