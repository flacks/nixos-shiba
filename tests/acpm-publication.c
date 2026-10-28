/* Actual ACPM request/capture paths; MMIO writes/observations are modeled faults. */
static const struct acpm_rx_limits publication_limits = {16, 4, 30, 120};
static struct acpm_chan sibling;
static bool sibling_initialized;

static struct acpm_xfer publication_reset(bool bounded)
{
    struct acpm_xfer x = reset();
    acpm.rx_limits = bounded ? &publication_limits : NULL;
    channel.bitmap_seqnum[0] = 0;
    require_reset_lock = require_reply_lock = true;
    require_publish_lock = bounded;
    return x;
}

static void arm_fault(void *index, unsigned mode, u32 old)
{
    publication_index = index;
    drop_index_write = mode == 1;
    stale_index_read = mode >= 2;
    index_read_value = mode == 2 ? old : UINT32_MAX;
}

static void terminal_checks(struct acpm_xfer *x)
{
    unsigned before_reads = reads, before_writes = writes, before_copies = copies;
    unsigned before_bells = doorbells;
    unsigned long reserved = channel.bitmap_seqnum[0];
    publication_index = NULL;
    assert(acpm.rx_error == -EIO);
    assert(acpm_do_xfer(&handle, x) == -EIO);
    assert(acpm_dequeue_by_polling(&channel, x) == -EIO);
    assert(reads == before_reads && writes == before_writes && copies == before_copies);
    assert(doorbells == before_bells && channel.bitmap_seqnum[0] == reserved);

    /* Another channel sees the same terminal state before transport/MMIO. */
    if (!sibling_initialized) {
        assert(!pthread_mutex_init(&sibling.tx_lock.native, NULL));
        sibling_initialized = true;
    }
    sibling.acpm = &acpm; sibling.qlen = 4; sibling.mlen = 16;
    sibling.admitted = sibling.poll_completion = true;
    acpm.chans = &sibling;
    assert(acpm_do_xfer(&handle, x) == -EIO);
    assert(reads == before_reads && writes == before_writes && copies == before_copies);
    assert(doorbells == before_bells);
    acpm.chans = &channel;
}

static void tx_cases(void)
{
    /* Discriminator first: the baseline publishes then rings after a lost write. */
    struct acpm_xfer x = publication_reset(true);
    arm_fault(channel.tx.front, 1, 0);
    int ret = acpm_do_xfer(&handle, &x);
    if (ret != -EIO || doorbells) {
        fprintf(stderr, "TX publication unconfirmed: ret=%d doorbells=%u expected EIO/0\n", ret, doorbells);
        assert(false);
    }
    terminal_checks(&x); cases++;

    for (unsigned q = 2; q <= 16; q++)
        for (unsigned front = 0; front < q; front++)
            for (unsigned mode = 0; mode < 4; mode++)
                for (unsigned response = 0; response < 2; response++) {
                    x = publication_reset(true); channel.qlen = q;
                    unsigned next = (front + 1) % q;
                    memory[0] = front; memory[1] = memory[2] = (next + 1) % q;
                    if (!response) { x.rxcnt = 0; x.rxd = NULL; }
                    arm_fault(channel.tx.front, mode, front);
                    ret = acpm_do_xfer(&handle, &x);
                    assert(index_written && index_readbacks == 1 && writes == 1 && copies == 1);
                    assert(memory[0] == (mode == 1 ? front : next));
                    assert(!memcmp(&memory[16 + front * 4], cmd, sizeof(u32) * 4));
                    if (mode) {
                        assert(ret == -EIO && !doorbells && !waits);
                        assert(test_bit(FIELD_GET(ACPM_PROTOCOL_SEQNUM, cmd[0]) - 1, channel.bitmap_seqnum));
                        terminal_checks(&x);
                    } else {
                        /* Response waiting is a separate modeled boundary here. */
                        assert(ret == 0 && doorbells == 1 && waits == 1 && !acpm.rx_error);
                    }
                    cases++;
                }
    x = publication_reset(true); acpm.rx_error = -ESHUTDOWN;
    assert(acpm_do_xfer(&handle, &x) == -ESHUTDOWN && !reads && !writes && !doorbells);
    cases++;
}

static void rx_cases(void)
{
    struct acpm_xfer x = publication_reset(true);
    scoped_guard(mutex, &channel.tx_lock) assert(!acpm_prepare_xfer(&channel, &x));
    memory[2] = 1; memory[128] = cmd[0]; memory[129] = 0x1234;
    arm_fault(channel.rx.rear, 1, 0);
    int ret = acpm_dequeue_by_polling(&channel, &x);
    if (ret != -EIO || reply[1]) {
        fprintf(stderr, "RX publication unconfirmed: ret=%d reply=%x expected EIO/unchanged\n", ret, reply[1]);
        assert(false);
    }
    assert(channel.rx_data[0].completed && saved[0][1] == 0x1234);
    terminal_checks(&x); cases++;

    for (unsigned q = 2; q <= 16; q++)
        for (unsigned rear = 0; rear < q; rear++)
            for (unsigned mode = 0; mode < 4; mode++)
                for (unsigned words = 0; words <= 4; words++) {
                    x = publication_reset(true); channel.qlen = q;
                    x.rxcnt = words; if (!words) x.rxd = NULL;
                    scoped_guard(mutex, &channel.tx_lock) assert(!acpm_prepare_xfer(&channel, &x));
                    unsigned front = (rear + 1) % q;
                    memory[2] = front; memory[3] = rear;
                    memory[128 + rear * 4] = cmd[0];
                    memory[129 + rear * 4] = 0x1234;
                    arm_fault(channel.rx.rear, mode, rear);
                    if (mode) {
                        scoped_guard(acpm_rx, &channel)
                            ret = acpm_capture_rx(&channel);
                        assert(ret == -EIO); /* The capture API must propagate failure itself. */
                    }
                    ret = acpm_dequeue_by_polling(&channel, &x);
                    assert(index_written && index_readbacks == 1 && writes == 1);
                    assert(memory[3] == (mode == 1 ? rear : front));
                    assert(channel.rx_data[0].completed && copies == (words ? 1U : 0U));
                    if (mode) {
                        assert(ret == -EIO && !reply[0] && !reply[1]);
                        assert(test_bit(0, channel.bitmap_seqnum));
                        terminal_checks(&x);
                    } else {
                        assert(ret == 0 && !acpm.rx_error && !channel.bitmap_seqnum[0]);
                        assert(reply[1] == (words > 1 ? 0x1234U : 0));
                    }
                    cases++;
                }
    x = publication_reset(true); arm_fault(channel.rx.rear, 1, 0);
    scoped_guard(acpm_rx, &channel) assert(acpm_capture_rx(&channel) == 0);
    assert(!index_written && !writes && !index_readbacks); cases++;
    x = publication_reset(true); acpm.rx_error = -ETIME;
    scoped_guard(acpm_rx, &channel) assert(acpm_capture_rx(&channel) == -ETIME);
    assert(!reads && !writes); cases++;
}

static void legacy_cases(void)
{
    struct acpm_xfer x = publication_reset(false);
    arm_fault(channel.tx.front, 1, 0);
    assert(acpm_do_xfer(&handle, &x) == 0 && doorbells == 1 && !index_readbacks);
    assert(!acpm.rx_error && !memory[0]); cases++;
    x = publication_reset(false);
    scoped_guard(mutex, &channel.tx_lock) assert(!acpm_prepare_xfer(&channel, &x));
    memory[2] = 1; memory[128] = cmd[0]; memory[129] = 0x1234;
    arm_fault(channel.rx.rear, 1, 0);
    assert(acpm_dequeue_by_polling(&channel, &x) == 0 && reply[1] == 0x1234);
    assert(!index_readbacks && !acpm.rx_error && !memory[3]); cases++;
}

int main(void)
{
    if (PUBLICATION_ONLY != 2) tx_cases();
    if (PUBLICATION_ONLY != 1) rx_cases();
    if (!PUBLICATION_ONLY) legacy_cases();
    printf("ACPM index publication: %u actual-C cases pass (UBSan; MMIO/response model)\n", cases);
    return 0;
}
