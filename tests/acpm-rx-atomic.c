static const struct acpm_rx_limits limits = {16, 16, 15, 240};
static struct acpm_xfer bounded_reset(void)
{
    struct acpm_xfer x = reset(); acpm.rx_limits = &limits;
    channel.bitmap_seqnum[0] = 0;
    for (unsigned i = 0; i < 64; i++) channel.rx_data[i].cmdcnt = 4;
    require_reset_lock = require_reply_lock = true;
    return x;
}
static int atomic_capture(void)
{
    guard(acpm_rx)(&channel);
    assert(irq_disabled && current_holds(&channel.rx_atomic_lock));
    return acpm_capture_rx(&channel);
}
static void between_checks(void)
{
    memory[2] = 1; memory[128] = 1U << 16; memory[129] = 456;
    callback_context = true;
    assert(atomic_capture() == 0);
    callback_context = false;
}
static void lifecycle(void)
{
    for (unsigned seq = 1; seq < 64; seq++) {
        struct acpm_xfer x = bounded_reset(); channel.seqnum = seq - 1;
        assert(acpm_prepare_xfer(&channel, &x) == 0);
        assert(FIELD_GET(ACPM_PROTOCOL_SEQNUM, cmd[0]) == seq);
        assert(!irq_disabled && !held_count && atomic_locks == 1 && !mutex_locks);
        memory[2] = 1; memory[128] = cmd[0]; memory[129] = seq;
        callback_context = true;
        assert(atomic_capture() == 0);
        callback_context = false;
        assert(!reply[1] && channel.rx_data[seq - 1].completed);
        assert(acpm_dequeue_by_polling(&channel, &x) == 0);
        assert(reply[1] == seq && !channel.bitmap_seqnum[0]);
        assert(!irq_disabled && !held_count && atomic_locks == 4 && !mutex_locks);
        cases++;
    }
    struct acpm_xfer x = bounded_reset();
    assert(acpm_prepare_xfer(&channel, &x) == 0);
    completion_hook = between_checks;
    assert(acpm_dequeue_by_polling(&channel, &x) == 0 && reply[1] == 456);
    assert(!irq_disabled && !held_count && !channel.bitmap_seqnum[0]); cases++;
    x = bounded_reset(); channel.bitmap_seqnum[0] = (1UL << 63) - 1;
    assert(acpm_prepare_xfer(&channel, &x) == -EBUSY);
    assert(!irq_disabled && !held_count && !mutex_locks); cases++;
    x = bounded_reset(); irq_disabled = true; callback_context = true;
    assert(atomic_capture() == 0);
    assert(irq_disabled && !held_count); irq_disabled = callback_context = false; cases++;
    x = bounded_reset();
    assert(acpm_prepare_xfer(&channel, &x) == 0);
    assert(acpm_dequeue_by_polling(&channel, &x) == -ETIME);
    assert(test_bit(0, channel.bitmap_seqnum) && !irq_disabled && !held_count); cases++;
    /* Unclaimed data fails and unlocks without rear publication. */
    bounded_reset(); memory[2] = 1; memory[128] = 1U << 16;
    assert(atomic_capture() == -EIO && !irq_disabled && !held_count && !writes); cases++;
}
static void geometry(void)
{
    for (unsigned q = 2; q <= 16; q++)
    for (unsigned front = 0; front < q; front++)
    for (unsigned rear = 0; rear < q; rear++) {
        bounded_reset(); channel.qlen = q; memory[2] = front; memory[3] = rear;
        unsigned count = (front + q - rear) % q;
        channel.bitmap_seqnum[0] = (1UL << count) - 1;
        for (unsigned j = 0; j < count; j++) {
            unsigned pos = (rear + j) % q;
            memory[128 + pos * 4] = (j + 1) << 16;
            memory[129 + pos * 4] = j + 100;
            channel.rx_data[j].rxcnt = 4;
        }
        callback_context = true; assert(atomic_capture() == 0); callback_context = false;
        assert(memory[3] == front && copies == count && writes == !!count);
        assert(!irq_disabled && !held_count && !mutex_locks && atomic_locks == 1);
        for (unsigned j = 0; j < count; j++) assert(saved[j][1] == j + 100);
        cases++;
    }
}
/* Hold capture mid-copy and prove prepare/copy/release share the same lock. */
static pthread_mutex_t coordination = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t condition = PTHREAD_COND_INITIALIZER;
static bool copying, release_capture, waiter_started, waiter_done;
static struct acpm_xfer pending;
static void stalled_copy(void)
{
    assert(irq_disabled && current_holds(&channel.rx_atomic_lock));
    pthread_mutex_lock(&coordination); copying = true; pthread_cond_broadcast(&condition);
    while (!release_capture) pthread_cond_wait(&condition, &coordination);
    pthread_mutex_unlock(&coordination);
}
static void *capturer(void *unused)
{
    callback_context = true; assert(atomic_capture() == 0);
    assert(!irq_disabled && !held_count); callback_context = false; return NULL;
}
static void *waiter(void *unused)
{
    pthread_mutex_lock(&coordination); waiter_started = true; pthread_cond_broadcast(&condition);
    pthread_mutex_unlock(&coordination);
    assert(acpm_dequeue_by_polling(&channel, &pending) == 0);
    assert(!irq_disabled && !held_count && !mutex_locks);
    pthread_mutex_lock(&coordination); waiter_done = true; pthread_cond_broadcast(&condition);
    pthread_mutex_unlock(&coordination); return NULL;
}
static void interleaving(void)
{
    for (unsigned round = 0; round < 64; round++) {
        pending = bounded_reset(); assert(acpm_prepare_xfer(&channel, &pending) == 0);
        memory[2] = 1; memory[128] = cmd[0]; memory[129] = round + 1;
        copying = release_capture = waiter_started = waiter_done = false;
        payload_copy_hook = stalled_copy;
        pthread_t producer, consumer;
        assert(!pthread_create(&producer, NULL, capturer, NULL));
        pthread_mutex_lock(&coordination);
        while (!copying) pthread_cond_wait(&condition, &coordination);
        pthread_mutex_unlock(&coordination);
        assert(!pthread_create(&consumer, NULL, waiter, NULL));
        pthread_mutex_lock(&coordination);
        while (!waiter_started) pthread_cond_wait(&condition, &coordination);
        assert(!waiter_done); release_capture = true; pthread_cond_broadcast(&condition);
        pthread_mutex_unlock(&coordination);
        assert(!pthread_join(producer, NULL) && !pthread_join(consumer, NULL));
        assert(waiter_done && reply[1] == round + 1 && !channel.bitmap_seqnum[0]); cases++;
    }
}
int main(void)
{
    lifecycle(); geometry(); interleaving();
    struct acpm_xfer x = reset(); bool native = false;
    assert(acpm_get_rx(&channel, &x, &native) == 0);
    assert(mutex_locks == 1 && !atomic_locks); cases++;
    printf("acpm-rx-atomic: %u cases passed\n", cases); return 0;
}
