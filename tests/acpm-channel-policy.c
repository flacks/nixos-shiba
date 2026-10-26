/* The policy selects a queue; the other descriptor is an opaque FW buffer. */
static struct acpm_channel_policy policy;
/* CAPTURED TABLE */

static void restricted(unsigned mask)
{
    reset(2);
    policy.mask = mask;
#ifdef HAS_CHANNEL_POLICY
    match.channel_policy = &policy;
    match.populate_children = false;
#endif
    match.acpm_clk_dev_name = NULL;
    for (unsigned i = 0; i < 2; i++) {
        descriptor(i)->reserved[0] = BIT(i);
        descriptor(i)->reserved[2] = 1;
    }
    descriptor(0)->reserved[2] = 2;
    descriptor(0)->qlen = 1;
    descriptor(0)->mlen = 2;
    descriptor(0)->rx_rear = descriptor(0)->tx_base = UINT32_MAX;
}

static void opaque_buffer(void)
{
    restricted(BIT(1));
    assert(acpm_probe(&target) == 0);
    assert(requests == 1 && command_allocs == 64);
    assert(clocks == 0 && populations == 0);
    struct acpm_info *info = target.data;
    assert(!info->chans[0].admitted && info->chans[1].admitted);
    assert(!info->chans[0].chan && !info->chans[0].rx_data[0].cmd);
    cleanup();
    assert(releases == 1 && bad_release_order == 0);
    cases++;
}

static void malformed_metadata(void)
{
    /* Even an unopened descriptor must identify a known table entry/type. */
    for (unsigned channel = 0; channel < 2; channel++) {
        const u32 ids[] = {2, 16, 256, UINT32_MAX};
        for (unsigned v = 0; v < 4; v++) {
            restricted(BIT(1)); descriptor(channel)->id = ids[v];
            reject_layout();
        }
        const u32 flags[] = {0, BIT(1 - channel), BIT(channel) | BIT(16), UINT32_MAX};
        for (unsigned v = 0; v < 4; v++) {
            restricted(BIT(1)); descriptor(channel)->reserved[0] = flags[v];
            reject_layout();
        }
        const u32 types[] = {0, 3, UINT32_MAX};
        for (unsigned v = 0; v < 3; v++) {
            restricted(BIT(1)); descriptor(channel)->reserved[2] = types[v];
            reject_layout();
        }
    }
    for (unsigned mode = 0; mode < 9; mode++) {
        restricted(BIT(1));
        struct acpm_chan_shmem *s = descriptor(1);
        if (mode == 0) s->reserved[2] = 2;
        if (mode == 1) s->reserved[0] |= BIT(30);
        if (mode == 2) s->reserved[0] |= BIT(31);
        if (mode == 3) s->poll_completion = 0;
        if (mode == 4) s->poll_completion = 2;
        if (mode == 5) s->mlen = 0;
        if (mode == 6) s->mlen = 2;
        if (mode == 7) s->qlen = 0;
        if (mode == 8) s->qlen = match.rx_headroom;
        reject_layout();
    }
    /* An invalid later entry must prevent acquisition of an earlier queue. */
    reset(2);
#ifdef HAS_CHANNEL_POLICY
    policy.mask = BIT(0); match.channel_policy = &policy;
#endif
    for (unsigned i = 0; i < 2; i++) {
        descriptor(i)->reserved[0] = BIT(i);
        descriptor(i)->reserved[2] = 1;
    }
    descriptor(1)->reserved[2] = 3;
    reject_layout();
}

static void captured_table(unsigned mask)
{
    reset(0);
    resource.end = resource.start + 0x58000 - 1;
    ((struct acpm_shmem *)((char *)memory + 0xa000))->num_chans = 16;
    for (unsigned i = 0; i < 16; i++)
        memcpy(descriptor(i), captured[i], sizeof(*descriptor(i)));
    policy.mask = mask;
#ifdef HAS_CHANNEL_POLICY
    match.channel_policy = &policy;
    match.populate_children = false;
#endif
    match.rx_headroom = 2;
    match.acpm_clk_dev_name = NULL;
}

static void masks_and_lifetimes(void)
{
    /* Only 1/2/4 are polling queues without late-init or SACPM flags. */
    for (unsigned mask = 0; mask <= 0xffff; mask++) {
        captured_table(mask);
        if (!mask || (mask & ~0x16U)) {
            reject_layout();
            continue;
        }
        assert(acpm_probe(&target) == 0);
        unsigned count = __builtin_popcount(mask);
        assert(requests == count && command_allocs == 64 * count);
        struct acpm_info *info = target.data;
        for (unsigned i = 0; i < 16; i++) {
            bool selected = (mask & BIT(i)) != 0;
            assert(info->chans[i].admitted == selected);
            assert(!!info->chans[i].chan == selected);
            assert(!!info->chans[i].rx_data[0].cmd == selected);
            assert(info->chans[i].rx_lock == selected);
        }
        cleanup(); assert(releases == count && !bad_release_order); cases++;
    }
    const u32 invalid_masks[] = {BIT(16), BIT(31), UINT32_MAX};
    for (unsigned i = 0; i < 3; i++) {
        captured_table(invalid_masks[i]); reject_layout();
        assert(!maps && !reads);
    }
    const u32 invalid_counts[] = {0, 1, 2, 17, UINT32_MAX};
    for (unsigned i = 0; i < 5; i++) {
        captured_table(BIT(2));
        ((struct acpm_shmem *)((char *)memory + 0xa000))->num_chans = invalid_counts[i];
        reject_layout(); assert(reads == 2);
    }
    for (unsigned failure = 1; failure <= 66; failure++) {
        captured_table(BIT(2)); fail_alloc = failure;
        assert(acpm_probe(&target) == -ENOMEM && !requests && !clocks);
        cleanup(); assert(!releases); cases++;
    }
    for (unsigned failure = 1; failure <= 2; failure++) {
        captured_table(BIT(1) | BIT(2)); fail_request = failure;
        assert(acpm_probe(&target) == -EBUSY && requests == failure);
        cleanup(); assert(releases == failure - 1 && !bad_release_order); cases++;
    }
    for (unsigned mode = 0; mode < 4; mode++) {
        captured_table(BIT(2));
        match.acpm_clk_dev_name = mode & 1 ? "test-acpm-clk" : NULL;
#ifdef HAS_CHANNEL_POLICY
        match.populate_children = (mode & 2) != 0;
#endif
        assert(acpm_probe(&target) == 0);
        assert(clocks == (mode & 1) && populations == !!(mode & 2));
        cleanup(); assert(releases == 1 && !bad_release_order); cases++;
    }
    /* Snapshot fields are read once; not a firmware coherence/ABA proof. */
    const unsigned fields[] = {0, 1, 3, 13, 14, 17};
    for (unsigned i = 0; i < 6; i++) {
        captured_table(BIT(2));
        mutate_addr = (u32 *)descriptor(2) + fields[i]; mutate_value = UINT32_MAX;
        assert(acpm_probe(&target) == 0 && mutate_seen == 1);
        struct acpm_info *info = target.data;
        assert(info->chans[2].id == 2 && info->chans[2].qlen == 5 && info->chans[2].mlen == 16);
        cleanup(); assert(releases == 1); cases++;
    }
    reset(2); match = acpm_gs101;
#ifdef HAS_CHANNEL_POLICY
    assert(!match.channel_policy && match.populate_children);
#endif
    assert(match.rx_headroom == 1);
    complete(2);
}

int main(void)
{
    opaque_buffer();
    malformed_metadata();
    masks_and_lifetimes();
    printf("ACPM explicit channel policy: %u cases passed\n", cases);
    return 0;
}
