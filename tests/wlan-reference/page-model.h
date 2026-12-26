// SPDX-License-Identifier: GPL-2.0-only
/* Model configuration accesses to PCI_BAR0_WIN. No BAR memory is mapped. */
static u32 page_value = 0x18001000;
static unsigned page_reads, page_writes, page_step, rechecks;

static void page_write(u32 value)
{
    assert(id_writes == 6 && !id_undos && selector_reads == 7);
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    if (!page_writes) {
        assert(id_transactions == CFG_READS && !page_reads);
        assert(value == 0x18000000 && page_value == 0x18001000);
    } else {
        assert(page_step == 7 && value == 0x18001000 && page_value == 0x18000000);
        assert(id_case != PAGE_FOREIGN && id_case != PAGE_WRONG_ID);
    }
    page_step = 0;
    assert(++page_writes <= 3);
    if (id_case == PAGE_DROP && page_writes == position) return;
    if (id_case == PAGE_STUCK && page_writes >= 2) return;
    page_value = value;
    if (id_case == PAGE_FOREIGN && position == 1) page_value = 0x18002000;
}

static u32 page_read(unsigned i)
{
    static const unsigned order[] = {4, 0x80, 0x88, 4, 0x80, 0x88, 4};
    assert(id_bus == 0x10100 && !memcmp(id_fields, final_route, sizeof(id_fields)));
    assert(++page_reads <= 39);
    if (!i) {
        assert(++rechecks <= 2);
        page_step = 0;
        return id_case == PAGE_WRONG_ID ? 0x444514e4 : 0x444414e4;
    }
    assert(page_step < ARRAY_SIZE(order) && 4 * i == order[page_step]);
    page_step++;
    u32 value = i == 1 ? 0x00100000 : i == 0x80 / 4 ? page_value : 0x00080080;
    if (id_case == PAGE_FOREIGN && position == 2 && i == 0x88 / 4) return value ^ 1;
    if (id_case == PAGE_FOREIGN && position == 3 && i == 1) return value | 4;
    if (id_case == PAGE_WRONG_ID || (id_case == PAGE_READ && page_reads == position))
        return ~0U;
    if (id_case == PAGE_DRIFT && page_reads == position)
        return value ^ (i == 1 ? 2U : 0x1000U);
    return value;
}

static void page_result(void)
{
    if (id_case == PAGE_WRONG_ID || id_case == PAGE_FOREIGN || id_case == PAGE_STUCK) {
        assert(page_writes == (id_case == PAGE_STUCK ? 3U : 1U));
        assert(page_value != 0x18001000 && rechecks);
        if (id_case == PAGE_WRONG_ID) assert(rechecks == 2);
        return;
    }
    assert(page_value == 0x18001000);
    if (id_case == PAGE_RESET) assert(!page_writes);
    if (id_case == PAGE_READ || id_case == PAGE_DRIFT)
        assert(page_writes == 2 && rechecks == 1);
    if (id_case == PAGE_DROP)
        assert(page_writes == (position == 1 ? 1U : 3U) && rechecks == 1);
    if (id_case == ID_OK)
        assert(page_writes == 2 && page_reads == 14 && !rechecks && page_step == 7);
}
