static void response_between_checks(void)
{
    memory[2] = 1; memory[128] = 1U << 16; memory[129] = 0x99887766;
    guard(mutex)(&channel.rx_lock);
    assert(acpm_capture_rx(&channel) == 0);
}

static void regression_cases(void)
{
    struct acpm_xfer x = reset();
    channel.qlen = 2; memory[2] = 1;
    memory[128] = 1U << 16; memory[129] = 0x12345678;
    channel.rx_data[0].rxcnt = 4;
    bool native = false;
    assert(acpm_get_rx(&channel, &x, &native) == 0 && native);
    assert(reply[1] == 0x12345678);
    assert(!memcmp(saved[0], &memory[128], 16));
    memory[2] = 0;
    memory[132] = 1U << 16; memory[133] = 0x87654321;
    native = true;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO && !native);
    assert(saved[0][1] == 0x12345678 && reply[1] == 0x12345678 && memory[3] == 1);
    x = reset(); memory[2] = 1; memory[128] = 1U << 16;
    channel.rx_data[0].rxcnt = 5;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO);
    assert(!native && !copies && !writes && !channel.rx_data[0].completed);
    x = reset(); memory[2] = 1; memory[128] = 1U << 16;
    channel.rx_data[0].rxcnt = 4; channel.rx_data[0].cmdcnt = 3;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO);
    assert(!native && !copies && !writes && !channel.rx_data[0].completed);
    x = reset(); memory[2] = 1; memory[128] = 1U << 16;
    channel.rx_data[0].rxcnt = 4;
    channel.bitmap_seqnum[0] &= ~1UL;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO);
    assert(!native && !copies && !writes && !channel.rx_data[0].completed);
    x = reset(); channel.bitmap_seqnum[0] = 0;
    require_reset_lock = true;
    assert(acpm_prepare_xfer(&channel, &x) == 0);
    assert(channel.bitmap_seqnum[0] == 1 && channel.rx_data[0].rxcnt == x.rxcnt);
    x = reset(); channel.rx_data[0].rxcnt = 4;
    require_reply_lock = true;
    completion_hook = response_between_checks;
    assert(acpm_dequeue_by_polling(&channel, &x) == 0);
    assert(reply[1] == 0x99887766 && !test_bit(0, channel.bitmap_seqnum));
    x = reset(); memory[2] = 1; memory[128] = 1U << 16;
    channel.rx_data[0].rxcnt = 4; channel.rx_data[0].cmd = NULL;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO);
    assert(!native && !copies && !writes && !channel.rx_data[0].completed);
    x = reset(); memory[2] = 1; memory[128] = 2U << 16;
    channel.rx_data[0].rxcnt = 4;
    script_addr = &memory[128]; script_values[0] = 1U << 16; script_len = 1;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO);
    assert(!native && !writes && !channel.rx_data[0].completed);
    x = reset(); channel.mlen = 0;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO);
    assert(!reads && !copies && !writes);
    x = reset(); channel.bitmap_seqnum[0] = 0;
    cmd[0] |= 0x8000005a;
    assert(acpm_prepare_xfer(&channel, &x) == 0);
    assert(FIELD_GET(ACPM_PROTOCOL_SEQNUM, cmd[0]) == 1);
    assert(acpm_prepare_xfer(&channel, &x) == 0);
    assert(FIELD_GET(ACPM_PROTOCOL_SEQNUM, cmd[0]) == 2);
    assert((cmd[0] & ~ACPM_PROTOCOL_SEQNUM) == 0x8000005a);
    cases += 11;
}

static int capture(void)
{
    guard(mutex)(&channel.rx_lock);
    return acpm_capture_rx(&channel);
}

static void geometry_and_slots(void)
{
    for (unsigned q = 2; q <= 16; q++)
        for (unsigned rear = 0; rear < q; rear++)
            for (unsigned front = 0; front < q; front++) {
                reset(); channel.qlen = q; memory[2] = front; memory[3] = rear;
                unsigned count = (front + q - rear) % q;
                for (unsigned j = 0; j < count; j++) {
                    unsigned pos = (rear + j) % q;
                    memory[128 + pos * 4] = (j + 1) << 16;
                    memory[129 + pos * 4] = 0x1000 + j;
                    channel.rx_data[j].rxcnt = 4;
                }
                assert(capture() == 0 && memory[3] == front);
                assert(writes == !!count && copies == count && reply[1] == 0);
                for (unsigned j = 0; j < 63; j++) {
                    assert(channel.rx_data[j].completed == (j < count));
                    if (j < count) assert(saved[j][1] == 0x1000 + j);
                }
                cases++;
            }
    for (unsigned seq = 1; seq < 64; seq++)
        for (unsigned words = 0; words <= 4; words++) {
            struct acpm_xfer x = reset();
            channel.bitmap_seqnum[0] = 1UL << (seq - 1);
            channel.rx_data[seq - 1].rxcnt = x.rxcnt = words;
            memory[2] = 1; memory[128] = cmd[0] = seq << 16;
            memory[129] = 0x99880000 | seq;
            assert(capture() == 0 && !reply[1]);
            assert(channel.rx_data[seq - 1].completed);
            assert(copies == !!words);
            assert(acpm_dequeue_by_polling(&channel, &x) == 0);
            assert(channel.bitmap_seqnum[0] == 0);
            if (words > 1) assert(reply[1] == (0x99880000 | seq));
            cases++;
        }
    for (unsigned width = 1; width <= 16; width++)
        for (unsigned cap = 0; cap <= 16; cap++)
            for (unsigned words = 0; words <= 17; words++) {
                reset(); channel.qlen = 2; channel.mlen = width * 4;
                memory[2] = 1; memory[128] = 1U << 16;
                channel.rx_data[0].cmdcnt = cap; channel.rx_data[0].rxcnt = words;
                bool valid = words <= width && words <= cap;
                assert(capture() == (valid ? 0 : -EIO));
                assert(channel.rx_data[0].completed == valid);
                assert(writes == valid && copies == (valid && words));
                cases++;
            }
    for (unsigned seq = 1; seq < 64; seq++) {
        reset(); channel.bitmap_seqnum[0] &= ~(1UL << (seq - 1));
        memory[2] = 1; memory[128] = seq << 16;
        channel.rx_data[seq - 1].rxcnt = 4;
        assert(capture() == -EIO && !copies && !writes);
        assert(!channel.rx_data[seq - 1].completed); cases++;
    }
    const unsigned bad_len[] = {0, 1, 2, 3, 5, UINT32_MAX};
    for (unsigned j = 0; j < 6; j++) {
        reset(); channel.mlen = bad_len[j];
        assert(capture() == -EIO && !reads && !writes); cases++;
    }
    for (unsigned q = 0; q < 2; q++) {
        reset(); channel.qlen = q;
        assert(capture() == -EIO && !reads && !writes); cases++;
    }
}

static void later_arrival(void)
{
    memory[2] = 2; memory[132] = 2U << 16; memory[133] = 222;
}

static void snapshot_and_errors(void)
{
    reset(); memory[2] = 1; memory[128] = 1U << 16; memory[129] = 111;
    channel.rx_data[0].rxcnt = channel.rx_data[1].rxcnt = 4;
    payload_copy_hook = later_arrival;
    assert(capture() == 0 && memory[3] == 1 && copies == 1);
    assert(channel.rx_data[0].completed && !channel.rx_data[1].completed);
    assert(capture() == 0 && memory[3] == 2 && copies == 2 && saved[1][1] == 222);
    cases++;
    reset(); memory[2] = 2; memory[128] = 1U << 16; memory[129] = 111;
    channel.rx_data[0].rxcnt = 4;
    assert(capture() == -EIO && channel.rx_data[0].completed && !writes);
    assert(saved[0][1] == 111 && !reply[1] && memory[3] == 0);
    unsigned copied = copies;
    assert(capture() == -EIO && copies == copied && !writes);
    cases++;
}

static void sequence_cycles(void)
{
    struct acpm_xfer x = reset(); channel.bitmap_seqnum[0] = 0;
    for (unsigned j = 0; j < 189; j++) {
        scoped_guard(mutex, &channel.tx_lock) assert(acpm_prepare_xfer(&channel, &x) == 0);
        unsigned seq = j % 63 + 1;
        assert(FIELD_GET(ACPM_PROTOCOL_SEQNUM, cmd[0]) == seq);
        unsigned pos = memory[3]; memory[2] = (pos + 1) % channel.qlen;
        memory[128 + pos * 4] = cmd[0]; memory[129 + pos * 4] = j + 1;
        assert(acpm_dequeue_by_polling(&channel, &x) == 0 && reply[1] == j + 1);
        assert(!channel.bitmap_seqnum[0]); cases++;
    }
    x = reset(); channel.bitmap_seqnum[0] = 0;
    for (unsigned j = 0; j < 63; j++) assert(acpm_prepare_xfer(&channel, &x) == 0);
    u32 before = cmd[0];
    assert(acpm_prepare_xfer(&channel, &x) == -EBUSY && cmd[0] == before);
    assert(channel.bitmap_seqnum[0] == (1UL << 63) - 1); cases++;
}

struct poller { struct acpm_xfer x; u32 tx[4], rx[4]; int result; };
static void *poll_response(void *raw)
{
    struct poller *p = raw;
    p->result = acpm_dequeue_by_polling(&channel, &p->x);
    return NULL;
}
static void concurrent_waiters(void)
{
    for (unsigned trial = 0; trial < 64; trial++) {
        reset(); channel.bitmap_seqnum[0] = 3;
        channel.rx_data[0].rxcnt = channel.rx_data[1].rxcnt = 4;
        memory[2] = 2; memory[128] = 1U << 16; memory[129] = 111;
        memory[132] = 2U << 16; memory[133] = 222;
        struct poller p[2] = {0}; pthread_t threads[2];
        for (unsigned j = 0; j < 2; j++) {
            p[j].tx[0] = (j + 1) << 16;
            p[j].x = (struct acpm_xfer){.txd=p[j].tx,.rxd=p[j].rx,.txcnt=4,.rxcnt=4};
            assert(!pthread_create(&threads[j],NULL,poll_response,&p[j]));
        }
        for (unsigned j = 0; j < 2; j++) assert(!pthread_join(threads[j],NULL));
        assert(!p[0].result && !p[1].result);
        assert(p[0].rx[1] == 111 && p[1].rx[1] == 222);
        assert(!channel.bitmap_seqnum[0] && copies == 2 && writes == 1);
        cases++;
    }
}

int main(void)
{
    regression_cases(); geometry_and_slots(); snapshot_and_errors();
    sequence_cycles(); concurrent_waiters();
    printf("ACPM cached RX: %u cases passed (modeled SRAM, pthread mutexes, UBSan)\n", cases);
    return 0;
}
