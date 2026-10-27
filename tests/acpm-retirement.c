/* Actual production request/receive paths; SRAM, time and raw locks are modeled. */
static const struct acpm_rx_limits limits = {4, 4, 6, 24};
static struct acpm_chan peer;
static u32 peer_saved[64][4];
static struct acpm_xfer bounded_reset(void)
{
    struct acpm_xfer x = reset(); acpm.rx_limits = &limits;
    channel.bitmap_seqnum[0] = 0;
    for (unsigned i = 0; i < 64; i++) channel.rx_data[i].cmdcnt = 4;
    require_reset_lock = require_reply_lock = require_publish_lock = true;
    memset(&peer, 0, sizeof(peer)); memset(peer_saved, 0, sizeof(peer_saved));
    peer.acpm = &acpm; peer.qlen = 4; peer.mlen = 16; peer.admitted = true;
    peer.rx.front = &memory[6]; peer.rx.rear = &memory[7]; peer.rx.base = &memory[192];
    for (unsigned i = 0; i < 64; i++) {
        peer.rx_data[i].cmd = peer_saved[i]; peer.rx_data[i].cmdcnt = 4;
    }
    return x;
}
static int capture(struct acpm_chan *ch)
{ guard(acpm_rx)(ch); assert(current_holds(&acpm.rx_atomic_lock)); return acpm_capture_rx(ch); }
static void fail_peer(void)
{ memory[6] = 1; assert(capture(&peer) == -EIO); }
static void prepare(struct acpm_xfer *x)
{ scoped_guard(mutex, &channel.tx_lock) assert(acpm_prepare_xfer(&channel, x) == 0); }
static void respond(unsigned value)
{
    memory[2] = 1; memory[128] = cmd[0]; memory[129] = value;
}
static void terminal(void)
{
    for (unsigned mode = 0; mode < 10; mode++) {
        struct acpm_xfer x = bounded_reset(); prepare(&x); respond(123);
        if (mode == 0) channel.qlen = 0;
        if (mode == 1) channel.mlen = 0;
        if (mode == 2) memory[2] = channel.qlen;
        if (mode == 3) memory[3] = channel.qlen;
        if (mode == 4) memory[128] = 0;
        if (mode == 5) channel.bitmap_seqnum[0] = 0;
        if (mode == 6) channel.rx_data[0].completed = true;
        if (mode == 7) channel.rx_data[0].cmdcnt = 3;
        if (mode == 8) channel.rx_data[0].cmd = NULL;
        if (mode == 9) { script_addr = &memory[128]; script_values[0] = 2U << 16; script_len = 1; }
        assert(capture(&channel) == -EIO && acpm.rx_error == -EIO && !writes);
        unsigned before = reads, copied = copies; unsigned long owned = channel.bitmap_seqnum[0];
        channel.qlen = 4; channel.mlen = 16; memory[2] = memory[3] = 0;
        assert(capture(&channel) == -EIO && reads == before && copies == copied);
        assert(acpm_dequeue_by_polling(&channel, &x) == -EIO && !reply[1]);
        assert(acpm_do_xfer(&handle, &x) == -EIO && !doorbells && !writes);
        assert(channel.bitmap_seqnum[0] == owned && reads == before); cases++;
    }
    for (unsigned seq = 1; seq < 64; seq++) {
        struct acpm_xfer x = bounded_reset(); channel.seqnum = seq - 1; prepare(&x);
        assert(FIELD_GET(ACPM_PROTOCOL_SEQNUM, cmd[0]) == seq);
        respond(seq); assert(capture(&channel) == 0);
        fail_peer(); unsigned before = reads;
        assert(acpm_dequeue_by_polling(&channel, &x) == -EIO && !reply[1]);
        assert(test_bit(seq - 1, channel.bitmap_seqnum) && reads == before);
        assert(saved[seq - 1][1] == seq); cases++;
    }
    struct acpm_xfer x = bounded_reset(); prepare(&x); respond(321); memory[2] = 2;
    assert(capture(&channel) == -EIO && channel.rx_data[0].completed && !writes);
    unsigned before = reads;
    memory[132] = 2U << 16;
    assert(capture(&channel) == -EIO && reads == before && saved[0][1] == 321);
    assert(acpm_dequeue_by_polling(&channel, &x) == -EIO && !reply[1]); cases++;
}
static void complete_at_deadline(void)
{
    assert(!irq_disabled); respond(456); assert(capture(&channel) == 0);
    fake_time = ACPM_POLL_TIMEOUT_US * 2;
}
static void fail_at_deadline(void)
{ assert(!irq_disabled); fail_peer(); fake_time = ACPM_POLL_TIMEOUT_US * 2; }
static void deadlines(void)
{
    struct acpm_xfer x = bounded_reset(); prepare(&x);
    assert(acpm_dequeue_by_polling(&channel, &x) == -ETIME);
    assert(acpm.rx_error == -ETIME && test_bit(0, channel.bitmap_seqnum));
    unsigned before = reads; respond(123);
    assert(capture(&channel) == -ETIME && reads == before);
    assert(acpm_do_xfer(&handle, &x) == -ETIME && !doorbells); cases++;
    x = bounded_reset(); prepare(&x); poll_delay_hook = complete_at_deadline;
    assert(acpm_dequeue_by_polling(&channel, &x) == 0 && reply[1] == 456);
    assert(!acpm.rx_error && !channel.bitmap_seqnum[0]); cases++;
    x = bounded_reset(); prepare(&x); poll_delay_hook = fail_at_deadline;
    assert(acpm_dequeue_by_polling(&channel, &x) == -EIO && acpm.rx_error == -EIO);
    assert(test_bit(0, channel.bitmap_seqnum) && !reply[1]); cases++;
    x = bounded_reset(); prepare(&x); respond(789);
    assert(acpm_dequeue_by_polling(&channel, &x) == 0 && reply[1] == 789);
    fail_peer(); assert(reply[1] == 789 && !channel.bitmap_seqnum[0]); cases++;
    x = bounded_reset(); x.rxcnt = 0; x.rxd = NULL; prepare(&x); respond(789);
    assert(acpm_dequeue_by_polling(&channel, &x) == 0 && !copies && !acpm.rx_error);
    assert(!channel.bitmap_seqnum[0]); cases++;
}
static unsigned writes_at_retirement;
static void retire_after_claim(void)
{
    if (!channel.bitmap_seqnum[0]) return;
    rx_unlock_hook = NULL; writes_at_retirement = writes;
    fail_peer();
}
static void retire_while_polling(void)
{ assert(!irq_disabled); fail_peer(); }
static void publication(void)
{
    for (unsigned blocked = 0; blocked < 2; blocked++) {
        struct acpm_xfer x = bounded_reset(); memory[2] = blocked;
        queue_poll_hook = retire_while_polling;
        assert(acpm_do_xfer(&handle, &x) == -EIO && !writes && !doorbells);
        assert(!channel.bitmap_seqnum[0]); cases++;
    }
    struct acpm_xfer x = bounded_reset(); rx_unlock_hook = retire_after_claim;
    assert(acpm_do_xfer(&handle, &x) == -EIO);
    assert(acpm.rx_error == -EIO && writes == writes_at_retirement && writes == 1);
    assert(doorbells == 1 && test_bit(0, channel.bitmap_seqnum)); cases++;
    x = bounded_reset(); x.txcnt = 0;
    assert(acpm_do_xfer(&handle, &x) == -EINVAL && !acpm.rx_error && !writes); cases++;
    x = bounded_reset(); channel.bitmap_seqnum[0] = (1UL << 63) - 1;
    assert(acpm_do_xfer(&handle, &x) == -EBUSY && !acpm.rx_error && !writes && !doorbells); cases++;
    x = bounded_reset(); prepare(&x);
    scoped_guard(mutex, &channel.tx_lock) acpm_close_mbox(&channel);
    assert(acpm.rx_error == -ESHUTDOWN && test_bit(0, channel.bitmap_seqnum));
    assert(acpm_dequeue_by_polling(&channel, &x) == -ESHUTDOWN); cases++;
    x = bounded_reset(); prepare(&x); fail_peer();
    scoped_guard(mutex, &channel.tx_lock) acpm_close_mbox(&channel);
    assert(acpm.rx_error == -EIO && test_bit(0, channel.bitmap_seqnum)); cases++;
    x = bounded_reset(); send_error = -EIO;
    assert(acpm_do_xfer(&handle, &x) == -EIO && acpm.rx_error == -ESHUTDOWN);
    unsigned before = reads;
    assert(acpm_do_xfer(&handle, &x) == -ESHUTDOWN && reads == before && doorbells == 1);
    assert(test_bit(0, channel.bitmap_seqnum)); cases++;
}
/* Deliberately stalled host hooks test exclusion; production never sleeps in RX. */
static pthread_mutex_t coordination = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t condition = PTHREAD_COND_INITIALIZER;
static bool stalled, release_stall, contender_started, contender_done;
static struct acpm_xfer pending;
static int waiter_result;
static void stalled_copy(void)
{
    assert(irq_disabled && current_holds(&acpm.rx_atomic_lock));
    pthread_mutex_lock(&coordination); stalled = true; pthread_cond_broadcast(&condition);
    while (!release_stall) pthread_cond_wait(&condition, &coordination);
    pthread_mutex_unlock(&coordination);
}
static void wait_stalled(void)
{
    pthread_mutex_lock(&coordination);
    while (!stalled) pthread_cond_wait(&condition, &coordination);
    pthread_mutex_unlock(&coordination);
}
static void release_when_contender_started(void)
{
    pthread_mutex_lock(&coordination);
    while (!contender_started) pthread_cond_wait(&condition, &coordination);
    assert(!contender_done); release_stall = true; pthread_cond_broadcast(&condition);
    pthread_mutex_unlock(&coordination);
}
static void announce_contender(bool done)
{
    pthread_mutex_lock(&coordination);
    if (done) contender_done = true; else contender_started = true;
    pthread_cond_broadcast(&condition); pthread_mutex_unlock(&coordination);
}
static void *failed_capture(void *unused)
{ callback_context = true; assert(capture(&channel) == -EIO); callback_context = false; assert(!irq_disabled); return NULL; }
static void *waiting_consumer(void *unused)
{ announce_contender(false); waiter_result = acpm_dequeue_by_polling(&channel, &pending); announce_contender(true); assert(!irq_disabled); return NULL; }
static void *successful_consumer(void *unused)
{ waiter_result = acpm_dequeue_by_polling(&channel, &pending); assert(!irq_disabled); return NULL; }
static void *retiring_peer(void *unused)
{ announce_contender(false); callback_context = true; fail_peer(); callback_context = false; announce_contender(true); assert(!irq_disabled); return NULL; }
static void interleavings(void)
{
    for (unsigned round = 0; round < 64; round++) {
        pending = bounded_reset(); prepare(&pending); respond(round + 1); memory[2] = 2;
        stalled = release_stall = contender_started = contender_done = false;
        payload_copy_hook = stalled_copy;
        pthread_t producer, consumer;
        assert(!pthread_create(&producer, NULL, failed_capture, NULL)); wait_stalled();
        assert(!pthread_create(&consumer, NULL, waiting_consumer, NULL)); release_when_contender_started();
        assert(!pthread_join(producer, NULL) && !pthread_join(consumer, NULL));
        assert(waiter_result == -EIO && !reply[1] && test_bit(0, channel.bitmap_seqnum));
        assert(channel.rx_data[0].completed && saved[0][1] == round + 1); cases++;
        pending = bounded_reset(); prepare(&pending); respond(round + 100);
        stalled = release_stall = contender_started = contender_done = false;
        reply_copy_hook = stalled_copy;
        assert(!pthread_create(&consumer, NULL, successful_consumer, NULL)); wait_stalled();
        assert(!pthread_create(&producer, NULL, retiring_peer, NULL)); release_when_contender_started();
        assert(!pthread_join(consumer, NULL) && !pthread_join(producer, NULL));
        assert(waiter_result == 0 && reply[1] == round + 100 && !channel.bitmap_seqnum[0]);
        assert(acpm.rx_error == -EIO); cases++;
    }
}
int main(void)
{
    terminal(); deadlines(); publication(); interleavings();
    reset(); memory[2] = channel.qlen; guard(mutex)(&channel.rx_lock);
    assert(acpm_capture_rx(&channel) == -EIO && !acpm.rx_error);
    memory[2] = 0; assert(acpm_capture_rx(&channel) == 0); cases++;
    printf("acpm-retirement: %u cases passed\n", cases); return 0;
}
