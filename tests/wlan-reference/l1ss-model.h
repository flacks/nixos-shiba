/* SPDX-License-Identifier: GPL-2.0-only */
/* The measured endpoint chain and a synthetic root with a serial number. */
static const struct { unsigned offset; u32 value; } ep_list[] = {
    {4, 0x00100000}, {0, 0x444414e4},
    {0x100, 0x13c10001}, {0x13c, 0x15010003}, {0x150, 0x16010004},
    {0x160, 0x1b010002}, {0x1b0, 0x22010018}, {0x220, 0x24010015},
    {0x240, 0x3001001e}, {0x300, 0x00010019},
}, root_list[] = {
    {0x100, 0x14820001}, {0x148, 0x15410003},
    {0x154, 0x1641001e}, {0x164, 0x00010018},
}, controls[] = {
    {4, 0x00100000},
    {0x158, 0x0001081f}, {0x15c, 0}, {0x160, 8},
    {0x244, 0x0002041e}, {0x248, 0x00000400}, {0x24c, 0x10},
};
static const struct { unsigned index; u32 value; } bad_root[] = {
    {21, 0x14810001}, {22, 0xa5a5144d}, {22, 0x15410000},
    {22, 0x1541ffff}, {22, 0x15400003}, {22, 0x14810003},
    {22, 0x14c10003}, {22, 0x15510003}, {22, 0x70010003},
    {23, 0x1643001e}, {23, 0x1601001e}, {24, 0x0001001e},
    {26, 0x15810003}, {28, 0x00010019},
};
static const unsigned command_index[] = {0, 10, 20, 29, 36, 43};
static unsigned ext_reads;

static unsigned l1_count(void)
{
    switch (id_case) {
    case ID_OK: return position == 2 ? BAR_CHECKS - 6 : BAR_CHECKS;
    case EXT_ERROR: return position;
    case L1_COMMAND: return command_index[position - 1] + 1;
    case L1_HEADER: return bad_root[position - 1].index + 1;
    case L1_CHANGE: return 37 + position;
    case L1_POINTER: return 2 + position + (position > 8 ? 2 : 0);
    default: return 0;
    }
}

static u32 l1_read(bool root, unsigned index)
{
    bool absent = id_case == ID_OK && position == 2;
    unsigned n = ext_reads++, slot;
    u32 word;

    assert(n < BAR_CHECKS && id_transactions == CFG_READS && id_writes == 6 && !id_undos);
    assert(id_reads == 150 + 32 * (CFG_READS + n));
    assert(id_guards == 10 + 2 * (CFG_READS + n));
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    if (n < 21) {
        slot = n % ARRAY_SIZE(ep_list);
        assert(!root && index * 4 == ep_list[slot].offset);
        word = ep_list[slot].value;
    } else if (n < 29) {
        slot = (n - 21) % ARRAY_SIZE(root_list);
        assert(root && index * 4 == root_list[slot].offset);
        word = root_list[slot].value;
        if (absent && slot == 2) word = 0x16410015;
    } else {
        slot = (n - 29) % (absent ? 4 : 7);
        if (absent && slot) slot += 3;
        assert(root == (slot > 0 && slot < 4) && index * 4 == controls[slot].offset);
        word = controls[slot].value;
    }
    if (n + 1 == l1_count()) {
        if (id_case == EXT_ERROR) return ~0U;
        if (id_case == L1_HEADER) return bad_root[position - 1].value;
        if (id_case == L1_POINTER) return word ^ 0x00400000;
        if (id_case == L1_COMMAND || id_case == L1_CHANGE) return word ^ 1;
    }
    return word;
}
