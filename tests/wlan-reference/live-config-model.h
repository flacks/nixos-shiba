// SPDX-License-Identifier: GPL-2.0-only
/* Model actual DBI and CFG0 MMIO during a direct scan. Every store is
 * checked independently of the PCI callbacks' returned words.
 */
static bool direct;
static unsigned stores, routes, observed;
static bool injected;
static void *corrupt_next;
static u32 corrupt_mask;

static bool shiba_direct_config(const struct shiba_phy_io *io)
{
    return direct && io == &regs;
}

static void *shiba_config_base(struct shiba_phy_io *io, bool downstream)
{
    assert(shiba_direct_config(io) && locked && created && !removed && current == &owner);
    return downstream ? endpoint : live;
}

static bool shiba_config_route(struct shiba_phy_io *io)
{
    assert(shiba_direct_config(io) && locked && created && !removed);
    routes++;
    if (fault == ROUTE && routes == index_fault) {
        injected = true;
        return false;
    }
    return fault != LINK_LOST || !injected;
}

static unsigned int config_offset(void *addr, bool *downstream)
{
    uintptr_t p = (uintptr_t)addr;
    *downstream = p - (uintptr_t)endpoint < sizeof(endpoint);
    uintptr_t off = p - (uintptr_t)(*downstream ? endpoint : live);
    assert(direct && locked && created && !removed && shiba_aperture.parent);
    assert(fault != LINK_LOST || !injected);
    assert(current == &owner && off < sizeof(live) && !(off & 1));
    return off;
}

static bool shiba_root_word(int offset);
static bool shiba_ep_word(int offset);

static u32 config_read(void *addr)
{
    bool downstream;
    unsigned off = config_offset(addr, &downstream);
    assert(!(off & 3) && (downstream ? shiba_ep_word(off) : shiba_root_word(off)));
    u32 v = (downstream ? endpoint : live)[off / 4];
    observed++;
    if (addr == corrupt_next || (fault == SAMPLE_DRIFT && observed == index_fault)) {
        injected = true;
        corrupt_next = NULL;
        return v ^ (fault == READBACK ? corrupt_mask : 1);
    }
    return v;
}

static void config_store(void *addr, unsigned width, u32 v)
{
    bool downstream;
    unsigned off = config_offset(addr, &downstream);
    unsigned shift = (off & 2) * 8;
    u32 mask = width == 2 ? 0xffff : ~0U;
    u32 *word = &(downstream ? endpoint : live)[off / 4];
    u32 initial = ((downstream ? original : saved)[off / 4] >> shift) & mask;

    assert(!(off & (width - 1)) && !((live[1] | endpoint[1]) & 7));
    assert(!downstream || child_registered);
    if (off == PCI_COMMAND)
        assert(width == 2 && !(v & (PCI_COMMAND_MASTER | PCI_COMMAND_MEMORY | PCI_COMMAND_IO)));
    assert(downstream || off != 0x44);
    if (downstream && off == 0x4c)
        assert(width == 2 && (v == 0x4008 || v == 0x4108));
    stores++;
    if (!injected && (!stopped || !fault || fault >= DROP)) {
        struct root_request req;
        assert(stores <= 35 && downstream == (stores > 16));
        if (stores <= 14)
            req = root_requests[stores - 1];
        else if (stores <= 16)
            req = (struct root_request){stores == 15 ? 0x3e : 0x8c, 2, 0};
        else if (stores <= 34) {
            req = ep_requests[stores - 17];
            if (req.offset == 0x4c) req.value &= ~PCI_PM_CTRL_PME_STATUS;
        } else
            req = (struct root_request){0x4c, 2, 0x4108};
        assert(off == req.offset && width == req.width && v == req.value);
        assert(!!stopped == (stores == 35));
    } else {
        /* After rejection or a hardware fault only roll back touched fields. */
        assert(v == initial && (*word >> shift & mask) != initial);
        assert(fault != FOREIGN_BAR || !downstream || off != 0x10);
    }
    if ((fault == DROP && stores == index_fault) ||
        (fault == STUCK_PAIR && downstream && off == 0x10 && v == 4) ||
        (fault == STUCK_PME && downstream && off == 0x4c && v == 0x4108)) {
        injected = true;
        return;
    }
    /* BAR type bits and unimplemented address bits are hardwired. */
    if (v == ~0U) {
        if (off == 0x10) v = downstream ? 0xffff0004 : 0xfff00004;
        if (downstream && off == 0x18) v = 0xffc00004;
        if (downstream && off == 0x20) v = 0xfff0000c;
    }
    if (v == 0xfffff800) v = downstream ? 0 : 0xffff0000;
    if (downstream && off == 0x4c) v |= *word & PCI_PM_CTRL_PME_STATUS;
    *word = (*word & ~(mask << shift)) | (v << shift);
    if (fault == READBACK && stores == index_fault) {
        corrupt_next = word;
        corrupt_mask = BIT(shift);
    }
    if (fault == FOREIGN_BAR && stores == 19) {
        injected = true;
        *word = 0x100004;
    }
}

static void writew(u16 v, void *addr) { config_store(addr, 2, v); }
static void writel(u32 v, void *addr) { config_store(addr, 4, v); }
