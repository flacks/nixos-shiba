// SPDX-License-Identifier: GPL-2.0-only
/* Model only the measured root port, one 4 KiB CFG0 window and one ID read. */
enum id_case {
    ID_OK, ID_RESOURCE, ID_WRONG_LINK, ID_WRONG_ATU, ID_READ, ID_PMU, ID_DROP,
    ID_EMPTY, ID_END
};
static enum id_case id_case;
static unsigned int id_reads, id_guards, id_writes, id_undos, id_transactions;
static u32 id_bus, id_fields[] = {0, 0, 0, 0, 0xfff, 0, 0};
static const u32 final_route[] = {4, 0x80000000, 0x60ffe000, 0, 0x60ffefff, 0x01000000, 0};
static unsigned id_cases(void)
{
    switch (id_case) {
    case ID_RESOURCE: return 5;
    case ID_WRONG_ATU: return 6;
    case ID_READ: return 225;
    case ID_PMU: return 20;
    case ID_DROP: return 12;
    case ID_EMPTY: return 4;
    default: return 1;
    }
}
static u32 id_read(void *p)
{
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    u32 word;
    if (p == &cfg_word) {
        static const u32 unavailable[] = {~0U, 0, 0xffff0001, 0x1234ffff};
        assert(id_writes == 6 && !id_undos && !id_transactions++);
        assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
        return id_case == ID_EMPTY ? unavailable[position-1] : 0x444414e4;
    }
    if (p == apb + 0x54 || p == apb + 0x74) word = 1;
    else if (p == apb + 0x2e8) word = 0;
    else if (p == apb + 0x2c8) word = 0x11;
    else if (p == bridge_page + 1) word = 0x100000;
    else if (p == bridge_page + 3) word = 0x10000;
    else if (p == bridge_page + 6) word = id_bus;
    else if (p == bridge_page + 15) word = 0x1ff;
    else if (p == bridge_page + 32) word = 0x30110000;
    else if (p == outbound_page + 129 || p == outbound_page + 257) word = 0;
    else {
        unsigned i;
        for (i = 0; i < ARRAY_SIZE(id_fields); i++) if (p == outbound_page + i) break;
        assert(i < ARRAY_SIZE(id_fields));
        word = id_fields[i];
    }
    id_reads++;
    return id_case == ID_READ && id_reads == position ? ~0U : word;
}
static void id_write(u32 v, void *p)
{
    static const unsigned sequence[] = {7, 2, 4, 5, 0, 1};
    assert(mapped == 8 && claims == 7 && reset_high && start_count && !stop_count);
    unsigned index = 7;
    u32 *field = &id_bus;
    if (p != bridge_page + 6) {
        for (index = 0; index < ARRAY_SIZE(id_fields); index++)
            if (p == outbound_page + index) break;
        assert(index < ARRAY_SIZE(id_fields));
        field = &id_fields[index];
    }
    assert(index == 1 || !id_fields[1]);
    bool undo = v == (index == 4 ? 0xfffU : 0U);
    if (undo) {
        assert(id_undos < id_writes && index == sequence[id_writes-1-id_undos]);
        id_undos++;
    } else {
        assert(!id_undos && id_writes < 6 && index == sequence[id_writes]);
        assert(v == (index == 7 ? 0x10100 : final_route[index]));
        id_writes++;
    }
    if (id_case != ID_DROP || position != id_writes + id_undos) *field = v;
}
static void id_result(int ret, bool uncertain)
{
    assert(start_count == 1 && stop_count == 1 && route_reads == 60 && route_guards == 4);
    assert(!reset_high && !enabled && raised == 1 && lowered == 1);
    assert(setup_count == 5 && undo_count == (uncertain ? 0 : 5));
    assert((!ret) == (id_case == ID_OK));
    if (id_case == ID_READ) assert(id_reads >= position);
    if (id_case == ID_PMU) assert(id_guards >= position);
    if (id_case == ID_DROP) assert(id_writes + id_undos >= position);
    if (id_case == ID_WRONG_ATU || id_case == ID_WRONG_LINK)
        assert(!id_reads && !id_writes && !id_transactions);
    if (!uncertain) {
        assert(!id_bus && id_undos == id_writes);
        for (unsigned i = 0; i < ARRAY_SIZE(id_fields); i++)
            assert(id_fields[i] == (i == 4 ? 0xfffU : 0U));
    }
    if (id_case == ID_OK || id_case == ID_EMPTY) {
        assert(!uncertain && id_reads == 225 && id_guards == 20 && id_transactions == 1);
        assert(id_writes == 6 && id_undos == 6);
    }
    if (id_case == ID_DROP) {
        assert(uncertain == (position > 6));
        assert(id_transactions == (position > 6));
        if (position == 7) assert(id_fields[1] == BIT(31) && id_undos == 1);
    }
}
