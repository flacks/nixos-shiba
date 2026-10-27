static struct acpm_channel_policy policy;
/* CAPTURED TABLE */

static void restricted(unsigned count)
{
    reset(count);
    policy.mask = (1U << count) - 1;
    match.channel_policy = &policy;
    match.acpm_clk_dev_name = NULL;
    match.populate_children = false;
    for (unsigned i = 0; i < count; i++) {
        descriptor(i)->reserved[0] = BIT(i);
        descriptor(i)->reserved[2] = 1;
    }
}

static void rejected(void)
{
    reject_layout();
    assert(command_allocs == 0 && requests == 0 && releases == 0);
}

static void accepted(unsigned count)
{
    assert(acpm_probe(&target) == 0);
    assert(requests == count && command_allocs == 64 * count);
    cleanup(); assert(releases == count && !bad_release_order);
    cases++;
}

static u32 *region(struct acpm_chan_shmem *s, unsigned n)
{
    u32 *fields[] = {&s->rx_base, &s->tx_base, &s->rx_front,
                     &s->rx_rear, &s->tx_front, &s->tx_rear};
    assert(n < 6);
    return fields[n];
}

static void metadata(void)
{
    const unsigned starts[] = {0xa000, 0xb000};
    const unsigned lengths[] = {sizeof(struct acpm_shmem), sizeof(struct acpm_chan_shmem)};
    for (unsigned n = 0; n < 6; n++) {
        unsigned size = n < 2 ? 64 : 4;
        for (unsigned m = 0; m < 2; m++) {
            const unsigned overlaps[] = {starts[m], starts[m] + lengths[m] - 4,
                                          starts[m] - size + 4};
            for (unsigned k = 0; k < 3; k++) {
                restricted(1); *region(descriptor(0), n) = overlaps[k];
                rejected();
            }
            const unsigned adjacent[] = {starts[m] - size, starts[m] + lengths[m]};
            for (unsigned k = 0; k < 2; k++) {
                restricted(1); *region(descriptor(0), n) = adjacent[k];
                accepted(1);
            }
        }
    }
    /* The table overlaps only reserved header words, so both parse correctly. */
    restricted(1);
    memmove((char *)memory + 0x9fc0, descriptor(0), sizeof(*descriptor(0)));
    ((struct acpm_shmem *)((char *)memory + 0xa000))->chans = 0x9fc0;
    rejected();
}

static void channels(void)
{
    restricted(1);
    accepted(1);
    restricted(2);
    accepted(2);
    for (unsigned a = 0; a < 6; a++)
        for (unsigned b = a + 1; b < 6; b++) {
            restricted(1);
            *region(descriptor(0), b) = *region(descriptor(0), a);
            rejected();
        }
    for (unsigned a = 0; a < 6; a++)
        for (unsigned b = 0; b < 6; b++)
            for (unsigned partial = 0; partial < 2; partial++) {
                restricted(2);
                *region(descriptor(1), b) = *region(descriptor(0), a) +
                    (partial ? (a < 2 ? 60 : 0) : 0);
                rejected();
            }
    restricted(3);
    policy.mask = BIT(0) | BIT(2);
    descriptor(2)->rx_base = descriptor(0)->rx_base;
    rejected();
    /* Unopened firmware buffers are still opaque, including their offsets. */
    restricted(2); policy.mask = BIT(1);
    descriptor(0)->rx_base = 0xa000;
    descriptor(0)->rx_rear = UINT32_MAX;
    accepted(1);
    /* Preserve the historical unrestricted GS101 profile. */
    reset(1); descriptor(0)->rx_base = 0xa000;
    descriptor(0)->tx_front = descriptor(0)->rx_rear;
    accepted(1);
}

static void captured_layouts(void)
{
    const unsigned masks[] = {2, 4, 16, 6, 18, 20, 22};
    for (unsigned n = 0; n < sizeof(masks) / sizeof(masks[0]); n++) {
        reset(0);
        resource.end = resource.start + 0x58000 - 1;
        struct acpm_shmem *h = (void *)((char *)memory + 0xa000);
        h->chans = CAPTURED_TABLE_OFFSET; h->num_chans = 16;
        memcpy((char *)memory + h->chans, captured, sizeof(captured));
        policy.mask = masks[n]; match.channel_policy = &policy;
        match.rx_headroom = 2; match.acpm_clk_dev_name = NULL;
        match.populate_children = false;
        accepted(__builtin_popcount(masks[n]));
    }
}

static void overlap_oracle(void)
{
#ifdef HAS_DISJOINT_LAYOUT
    const size_t offsets[] = {0, 1, 4, 8, UINT32_MAX - 4, UINT32_MAX, SIZE_MAX - 4, SIZE_MAX};
    const size_t lengths[] = {0, 1, 4, 8, UINT32_MAX, SIZE_MAX};
    for (unsigned a = 0; a < 8; a++)
        for (unsigned b = 0; b < 8; b++)
            for (unsigned n = 0; n < 6; n++)
                for (unsigned m = 0; m < 6; m++) {
                    struct acpm_sram_span x = {offsets[a], lengths[n]}, y = {offsets[b], lengths[m]};
                    bool overlap = x.size && y.size &&
                        (__uint128_t)x.offset < (__uint128_t)y.offset + y.size &&
                        (__uint128_t)y.offset < (__uint128_t)x.offset + x.size;
                    assert(acpm_spans_overlap(&x, &y) == overlap);
                    cases++;
                }
#endif
}

int main(void)
{
    metadata();
    channels();
    captured_layouts();
    overlap_oracle();
    printf("ACPM disjoint queue layout: %u cases passed\n", cases);
    return 0;
}
