static struct acpm_channel_policy policy;
static struct acpm_rx_limits limits;
static void bounded(unsigned channels)
{
    reset(channels);
    policy.mask = BIT(channels) - 1; match.channel_policy = &policy;
    limits = (struct acpm_rx_limits){4, 4, 3 * channels, 12 * channels};
    match.rx_limits = &limits;
    for (unsigned i = 0; i < channels; i++) {
        descriptor(i)->reserved[0] = BIT(i); descriptor(i)->reserved[2] = 1;
    }
}
static void reject_budget(void)
{
    assert(acpm_probe(&target) == -EINVAL);
    assert(command_allocs == 0 && requests == 0);
    cleanup(); cases++;
}
static void discovery(void)
{
    bounded(1); descriptor(0)->qlen = 5; reject_budget();
    bounded(1); limits.max_batch_messages = 2; reject_budget();
    bounded(1); limits.max_batch_words = 11; reject_budget();
    bounded(1); limits.max_message_words = 3; reject_budget();
    bounded(2); limits.max_batch_messages = 5; reject_budget();
    bounded(2); limits.max_batch_words = 23; reject_budget();
    bounded(2); descriptor(1)->qlen = 5; reject_budget();
    bounded(1); match.channel_policy = NULL; reject_budget();
    for (unsigned field = 0; field < 4; field++) {
        bounded(1);
        if (field == 0) limits.max_qlen = 0;
        if (field == 1) limits.max_message_words = 0;
        if (field == 2) limits.max_batch_messages = 0;
        if (field == 3) limits.max_batch_words = 0;
        reject_budget();
    }
    for (unsigned channels = 1; channels <= 4; channels++) {
        bounded(channels);
        assert(acpm_probe(&target) == 0);
        struct acpm_info *info = target.data;
        assert(info->rx_limits == &limits && requests == channels);
        for (unsigned i = 0; i < channels; i++)
            assert(info->chans[i].rx_atomic_lock == 1 && info->chans[i].rx_data[0].cmdcnt == 4);
        cleanup(); cases++;
    }
    /* Unopened firmware buffers do not contribute; they still need an owner. */
    bounded(2); policy.mask = 1;
    descriptor(1)->reserved[2] = 2; descriptor(1)->qlen = UINT32_MAX;
    descriptor(1)->mlen = UINT32_MAX; descriptor(1)->tx_base = UINT32_MAX;
    limits.max_batch_messages = 3; limits.max_batch_words = 12;
    assert(acpm_probe(&target) == 0 && requests == 1); cleanup(); cases++;
    /* Legacy admission is not capped by values from a different profile. */
    reset(1); descriptor(0)->qlen = 16; descriptor(0)->mlen = 64;
    complete(1); assert(!acpm_gs101.rx_limits);
}
static void arithmetic(void)
{
    struct acpm_chan chans[4] = {0};
    struct acpm_info info = {.chans = chans, .channel_policy = &policy, .rx_limits = &limits};
    const u32 qvals[] = {0, 1, 2, 3, 5, 16, UINT32_MAX};
    const u32 mvals[] = {0, 1, 4, 16, 64, UINT32_MAX - 3, UINT32_MAX};
    const u32 caps[] = {0, 1, 2, 4, 16, 128, UINT32_MAX};
    for (unsigned q = 0; q < 7; q++)
    for (unsigned m = 0; m < 7; m++)
    for (unsigned c = 0; c < 7; c++)
    for (unsigned count = 1; count <= 4; count++)
    for (unsigned which = 0; which < 4; which++) {
        limits = (struct acpm_rx_limits){UINT32_MAX, UINT32_MAX, UINT32_MAX, UINT32_MAX};
        if (which == 0) limits.max_qlen = caps[c];
        if (which == 1) limits.max_message_words = caps[c];
        if (which == 2) limits.max_batch_messages = caps[c];
        if (which == 3) limits.max_batch_words = caps[c];
        info.num_chans = count;
        bool valid = limits.max_qlen >= 2 && limits.max_message_words &&
                     limits.max_batch_messages && limits.max_batch_words;
        __uint128_t messages = 0, words = 0;
        for (unsigned i = 0; i < count; i++) {
            chans[i].admitted = true; chans[i].qlen = qvals[q]; chans[i].mlen = mvals[m];
            if (chans[i].qlen < 2 || chans[i].qlen > limits.max_qlen ||
                !chans[i].mlen || chans[i].mlen % 4 || chans[i].mlen / 4 > limits.max_message_words)
                valid = false;
            if (chans[i].qlen) {
                messages += chans[i].qlen - 1;
                words += (__uint128_t)(chans[i].qlen - 1) * (chans[i].mlen / 4);
            }
        }
        valid = valid && messages <= limits.max_batch_messages && words <= limits.max_batch_words;
        assert(acpm_validate_rx_limits(&info) == (valid ? 0 : -EINVAL)); cases++;
    }
}
int main(void)
{
    discovery(); arithmetic();
    printf("acpm-rx-limits: %u cases passed\n", cases);
    return 0;
}
