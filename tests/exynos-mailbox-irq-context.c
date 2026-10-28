/* Context/IRQ chip/locks are models; driver and forced-thread selection are actual C. */
struct irqaction {
    irqreturn_t (*handler)(int, void *), (*thread_fn)(int, void *);
    unsigned long flags, thread_flags;
    void *dev_id;
    unsigned irq;
    const char *name;
    struct irqaction *secondary;
};
/* ACTUAL THREAD FLAGS */
static bool force_irqthreads(void) { return model_rt; }
static irqreturn_t irq_default_primary_handler(int irq, void *data) { abort(); }
static irqreturn_t irq_forced_secondary_handler(int irq, void *data) { abort(); }
#define kzalloc_obj(type) calloc(1, sizeof(type))
static void set_bit(unsigned bit, unsigned long *word) { *word |= 1UL << bit; }
/* ACTUAL FORCED THREADING */

static unsigned notifications[3], guarded_reads, guarded_writes;
static int fail_phase;

static void observe_mmio(const void *p, bool write)
{
    assert(irqs_disabled);
    assert(!model_rt || raw_depth);
    if (write) guarded_writes++; else guarded_reads++;
}

static void receive_context(struct mbox_client *cl, void *data)
{
    struct exynos_mbox_rx_msg *msg = data;
    assert(!primary_context && !irqs_disabled && !raw_depth);
    assert(msg->phase <= EXYNOS_MBOX_RX_FAULT);
    notifications[msg->phase]++;
    assert(msg->client_result == -EINPROGRESS);
    msg->client_result = msg->phase == fail_phase ? -EIO : 0;
}

static irqreturn_t primary(void)
{
    assert(!primary_context && !raw_depth && !irqs_disabled);
    primary_context = irqs_disabled = true;
    irqreturn_t ret = irq_top(80, irq_data);
    assert(primary_context && irqs_disabled && !raw_depth);
    primary_context = irqs_disabled = false;
    return ret;
}

static void select_primary(void)
{
    struct irqaction action = {.handler=irq_top, .thread_fn=irq_bottom,
                               .flags=irq_flags, .dev_id=irq_data};
    assert(irq_setup_forced_threading(&action) == 0);
    assert(action.handler == irq_top && action.thread_fn == irq_bottom);
    assert(!action.secondary && !action.thread_flags);
    if (model_rt) {
        /* Control: without ONESHOT the same actual core routine forces it. */
        action.flags &= ~IRQF_ONESHOT;
        assert(irq_setup_forced_threading(&action) == 0);
        assert(action.handler == irq_default_primary_handler);
        assert(action.thread_fn == irq_top && action.secondary);
        assert(action.secondary->thread_fn == irq_bottom);
        assert(action.thread_flags & (1UL << IRQTF_FORCED_THREAD));
        free(action.secondary);
    }
}

static void exercise(unsigned bitmap, unsigned scenario)
{
    reset(true, BIT(2));
    match.rx_mask = bitmap;
    registers[0x28 / 4] = 0xffff & ~bitmap;
    memset(notifications, 0, sizeof(notifications));
    guarded_reads = guarded_writes = 0;
    fail_phase = scenario == 4 ? EXYNOS_MBOX_RX_PENDING :
                 scenario == 5 ? EXYNOS_MBOX_RX_RESCAN : -1;
    assert(exynos_mbox_probe(&target) == 0);
    struct exynos_mbox *b = target.dev.driver_data;
    struct mbox_chan *rx = &b->mbox->chans[16];
    struct mbox_client client = {.dev=&target.dev, .rx_callback=receive_context};
    assert(__mbox_bind_client(rx, &client) == 0);
    select_primary();
    mmio_observer = observe_mmio;

    if (scenario < 6) {
        if (scenario) registers[0x2c / 4] = bitmap;
        if (scenario == 2) registers[0x28 / 4] &= ~BIT(2);
        if (scenario == 3) registers[0x2c / 4] |= BIT(31);
        assert(primary() == (scenario ? IRQ_WAKE_THREAD : IRQ_NONE));
        assert(!writes && !notifications[0] && !notifications[1] && !notifications[2]);
        assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
        bool fault = scenario >= 2;
        unsigned ack = scenario == 1 || scenario == 5;
        assert(writes == ack && guarded_writes == ack);
        assert(notifications[EXYNOS_MBOX_RX_PENDING] == (scenario == 1 || scenario >= 4));
        assert(notifications[EXYNOS_MBOX_RX_RESCAN] == ack);
        assert(notifications[EXYNOS_MBOX_RX_FAULT] == fault);
        assert(irq_depth == fault);
        if (fault) {
            unsigned before = reads;
            assert(primary() == IRQ_NONE && reads == before);
            assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
            assert(notifications[EXYNOS_MBOX_RX_FAULT] == 1);
        }
    } else {
        struct exynos_mbox_msg tx = {.chan_id=2, .chan_type=0};
        if (scenario == 6) registers[0x28 / 4] &= ~BIT(2);
        sent(&b->mbox->chans[0], &tx, scenario == 6 ? -EIO : 0);
        assert(writes == (scenario == 7) && irq_wakes == (scenario == 6));
        assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
        assert(notifications[EXYNOS_MBOX_RX_FAULT] == (scenario == 6));
    }
    assert(!raw_depth && !irqs_disabled && !primary_context);
    mbox_free_channel(rx);
    unsigned before = reads;
    assert(primary() == IRQ_NONE && reads == before);
    assert(irq_depth == 1 && irq_syncs);
    cleanup();
    assert(!raw_depth && !irqs_disabled && !primary_context);
    cases++;
}

int main(void)
{
    const unsigned bitmaps[] = {BIT(0), BIT(3), BIT(15), 0xb868, 0xfffb};
    for (unsigned rt = 0; rt < 2; rt++) {
        model_rt = rt;
        for (unsigned i = 0; i < sizeof(bitmaps)/sizeof(*bitmaps); i++)
            for (unsigned scenario = 0; scenario < 8; scenario++)
                exercise(bitmaps[i], scenario);
    }
    printf("Exynos actual-C IRQ context: %u cases passed (modeled RT/non-RT, UBSan)\n", cases);
    return 0;
}
