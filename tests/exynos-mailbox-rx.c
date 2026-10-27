static unsigned received;
static unsigned faults;
static bool mutate_notification;
static bool lose_mask;
static int omit_phase;
static bool mutate_fault;
static int tx_fault_phase;
static int events[8];
static unsigned event_count;
static int client_error, error_phase;
static bool relaxed_status, drain_model;
static unsigned expected_pending;
static unsigned queue[8], copied[8], queue_count, copied_count;
static int stall_phase;
static bool callback_waiting, release_callback, free_completed;
static void rx_profile(void)
{
    reset(true, BIT(2));
    received = 0;
    faults = 0;
    mutate_notification = false;
    lose_mask = false;
    omit_phase = -1; client_error = 0; error_phase = -1;
    mutate_fault = false; tx_fault_phase = -1; event_count = 0;
    relaxed_status = drain_model = false;
    expected_pending = BIT(3);
    queue_count = copied_count = 0;
    stall_phase = -1;
    callback_waiting = release_callback = free_completed = false;
#ifdef HAS_RX_LIFECYCLE
    match.rx_mask = BIT(3);
#endif
    registers[0x28 / 4] = 0xffff & ~BIT(3);
}

static void wait_callback(int phase)
{
    if (phase == stall_phase) {
        pthread_mutex_lock(&irq_coord);
        callback_waiting = true; pthread_cond_broadcast(&irq_condition);
        while (!release_callback) pthread_cond_wait(&irq_condition, &irq_coord);
        pthread_mutex_unlock(&irq_coord);
    }
}

static void receive(struct mbox_client *cl, void *data)
{
#ifdef HAS_RX_EVENTS
    struct exynos_mbox_rx_msg *msg = data;
    assert(event_count < 8); events[event_count++] = msg->phase;
#ifdef HAS_RX_CLIENT_RESULT
    assert(msg->client_result == -EINPROGRESS);
#endif
    if (msg->phase == EXYNOS_MBOX_RX_FAULT) {
        assert(msg->pending == 0 && msg->result == -EIO);
        faults++;
#ifdef HAS_RX_CLIENT_RESULT
        if (mutate_fault) {
            msg->pending = UINT32_MAX; msg->phase = EXYNOS_MBOX_RX_PENDING;
            msg->result = 0; msg->client_result = 0;
        }
#endif
        wait_callback(EXYNOS_MBOX_RX_FAULT);
        return;
    }
    assert(msg->pending == expected_pending && msg->result == 0);
    assert(msg->phase == (received % 2 ? EXYNOS_MBOX_RX_RESCAN : EXYNOS_MBOX_RX_PENDING));
    if (!relaxed_status)
        assert((registers[0x2c / 4] & expected_pending) == (received % 2 ? 0 : expected_pending));
    if (msg->phase == EXYNOS_MBOX_RX_RESCAN) assert(posted_ack == 0);
    if (drain_model) {
        assert(copied_count + queue_count <= 8);
        memcpy(copied + copied_count, queue, queue_count * sizeof(*queue));
        copied_count += queue_count; queue_count = 0;
    }
    int phase = msg->phase;
    if (mutate_notification) {
        msg->pending = UINT32_MAX;
        msg->phase = EXYNOS_MBOX_RX_FAULT;
        msg->result = -EINVAL;
    }
    if (lose_mask && !(received % 2)) registers[0x28 / 4] |= BIT(3);
#ifdef HAS_RX_CLIENT_RESULT
    if (phase != omit_phase) msg->client_result = phase == error_phase ? client_error : 0;
#endif
#endif
    if (phase == tx_fault_phase) {
        registers[0x28 / 4] &= ~BIT(2);
        struct exynos_mbox *b = cl->dev->driver_data;
        struct exynos_mbox_msg tx = {.chan_id=2,.chan_type=0};
        sent(&b->mbox->chans[0], &tx, -EIO);
    }
    received++;
    wait_callback(phase);
}

static void geometry(void)
{
    for (unsigned n = 0; n < 7; n++) {
        rx_profile();
        if (n == 0) match.intgr_shift = 1;
        if (n == 1) match.intmr = 0x24;
        if (n == 2) match.intgr = 0x8;
        if (n == 3) match.num_chans = 32;
        if (n == 4) match.rx_mask = BIT(16);
        if (n == 5) match.rx_mask = BIT(2);
        if (n == 6) match.preserve_irq_mask = false;
        assert(exynos_mbox_probe(&target) == -EINVAL);
        assert(!allocations && !maps && !clock_gets && !reads && !writes && !irq_requests);
        cleanup(); cases++;
    }
}

static void basic_cases(void)
{
    geometry();
    rx_profile(); mmio_resource.end = mmio_resource.start + 0x42;
    assert(exynos_mbox_probe(&target) == -EINVAL);
    assert(!allocations && !maps && !clock_gets && !reads && !writes && !irq_requests);
    cleanup(); cases++;
    rx_profile();
    assert(exynos_mbox_probe(&target) == 0);
    struct exynos_mbox *b = target.dev.driver_data;
    assert(b->mbox->num_chans == 17);
    struct of_phandle_args spec = {.args_count = 1, .args = {16}};
    assert(exynos_mbox_of_xlate(b->mbox, &spec) == &b->mbox->chans[16]);
    struct exynos_mbox_msg msg = {.chan_id = 2, .chan_type = 0};
    sent(&b->mbox->chans[0], &msg, -ESHUTDOWN);
    assert(writes == 0);
    assert(irq_requests == 1 && irq_depth == 1 && irq_enables == 0);
    struct mbox_client client = {.dev = &target.dev, .rx_callback = receive};
    assert(__mbox_bind_client(&b->mbox->chans[16], &client) == 0);
    assert(irq_depth == 0 && irq_enables == 1);
    sent(&b->mbox->chans[0], &msg, 0);
    assert(writes == 1);
    registers[0x2c / 4] = BIT(3);
    assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
    assert(writes == 1 && received == 0);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
    assert(received == 2 && writes == 2 && registers[0x24 / 4] == BIT(3));
    mbox_free_channel(&b->mbox->chans[16]);
    assert(irq_depth == 1 && irq_syncs && module_refs == 0);
    sent(&b->mbox->chans[0], &msg, -ESHUTDOWN);
    assert(__mbox_bind_client(&b->mbox->chans[16], &client) == -ESHUTDOWN);
    cleanup(); cases++;
    rx_profile();
    assert(exynos_mbox_probe(&target) == 0);
    b = target.dev.driver_data;
    assert(__mbox_bind_client(&b->mbox->chans[16], &client) == 0);
    registers[0x28 / 4] &= ~BIT(2);
    sent(&b->mbox->chans[0], &msg, -EIO);
    assert(irq_depth == 1 && irq_wakes == 1 && writes == 0);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED && faults == 1);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED && faults == 1);
    registers[0x28 / 4] = 0xffff & ~BIT(3);
    sent(&b->mbox->chans[0], &msg, -ESHUTDOWN);
    cleanup(); cases++;
    rx_profile();
    assert(exynos_mbox_probe(&target) == 0);
    b = target.dev.driver_data;
    assert(__mbox_bind_client(&b->mbox->chans[16], &client) == 0);
    lose_mask = true;
    registers[0x2c / 4] = BIT(3);
    assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
    assert(faults == 1 && received == 1 && writes == 0 && irq_depth == 1);
    assert(registers[0x2c / 4] == BIT(3));
    cleanup(); cases++;
    rx_profile();
    assert(exynos_mbox_probe(&target) == 0);
    b = target.dev.driver_data;
    assert(__mbox_bind_client(&b->mbox->chans[16], &client) == 0);
    registers[0x28 / 4] &= ~BIT(7);
    registers[0x2c / 4] = BIT(3) | BIT(7);
    assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
    assert(faults == 1 && received == 0 && irq_depth == 1 && writes == 0);
    sent(&b->mbox->chans[0], &msg, -ESHUTDOWN);
    assert(registers[0x2c / 4] == (BIT(3) | BIT(7)));
    cleanup(); cases++;
    rx_profile();
    assert(exynos_mbox_probe(&target) == 0);
    b = target.dev.driver_data;
    assert(__mbox_bind_client(&b->mbox->chans[16], &client) == 0);
    mutate_notification = true;
    registers[0x2c / 4] = BIT(3);
    assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
    assert(received == 2 && registers[0x24 / 4] == BIT(3));
    cleanup(); cases++;
    rx_profile(); registers[0x28 / 4] |= BIT(3);
    assert(exynos_mbox_probe(&target) == -EIO);
    assert(writes == 0);
    cleanup(); cases++;
}

static struct mbox_client rx_client;
static struct exynos_mbox *open_rx(void)
{
    assert(exynos_mbox_probe(&target) == 0);
    struct exynos_mbox *b = target.dev.driver_data;
    rx_client = (struct mbox_client){.dev = &target.dev, .rx_callback = receive};
    assert(__mbox_bind_client(&b->mbox->chans[16], &rx_client) == 0);
    return b;
}

static void masks_and_status(void)
{
    for (unsigned mask = 0; mask <= 0xffff; mask++) {
        rx_profile(); registers[0x28 / 4] = mask;
        int expected = mask == (0xffff & ~BIT(3)) ? 0 : -EIO;
        assert(exynos_mbox_probe(&target) == expected);
        assert(writes == 0 && registers[0x28 / 4] == mask);
        cleanup(); cases++;
    }
    for (unsigned status = 0; status <= 0xffff; status++) {
        rx_profile(); open_rx(); registers[0x2c / 4] = status;
        bool pending = status & BIT(3);
        assert(irq_top(80, irq_data) == (pending ? IRQ_WAKE_THREAD : IRQ_NONE));
        if (pending) assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
        assert(faults == 0 && received == (pending ? 2 : 0));
        assert(writes == pending);
        assert(registers[0x2c / 4] == (status & ~BIT(3)));
        cleanup(); cases++;
    }
    const u32 upper[] = {BIT(16), BIT(31), UINT32_MAX};
    for (unsigned i = 0; i < 3; i++) {
        rx_profile(); open_rx(); registers[0x2c / 4] = upper[i];
        assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
        assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
        assert(faults == 1 && !received && !writes);
        cleanup(); cases++;
    }
}

static void arrival_on_clear(u32 ack)
{ assert(ack == BIT(3)); queue[queue_count++] = 222; registers[0x2c / 4] |= BIT(3); }
static void arrival_after_clear(u32 ack)
{ assert(ack == BIT(3)); queue[queue_count++] = 333; registers[0x2c / 4] |= BIT(3); }

static void clear_races(void)
{
    for (unsigned late = 0; late < 2; late++) {
        rx_profile(); open_rx(); drain_model = relaxed_status = true;
        queue[queue_count++] = 111; registers[0x2c / 4] = BIT(3);
        if (late) ack_flush_hook = arrival_after_clear;
        else ack_write_hook = arrival_on_clear;
        assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
        assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
        assert(received == 2 && !faults && copied_count == 2 && !queue_count);
        assert(copied[0] == 111 && copied[1] == (late ? 333 : 222));
        ack_write_hook = ack_flush_hook = NULL;
        assert(irq_depth == 0 && registers[0x2c / 4] == (late ? BIT(3) : 0));
        if (late) {
            assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
            assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
            assert(received == 4 && copied_count == 2 && !faults);
        }
        cleanup(); cases++;
    }
}

static void aggregate_routing(void)
{
    const u32 bitmaps[] = {BIT(0), BIT(15), 0xb868, 0xfffb};
    for (unsigned i = 0; i < 4; i++) {
        rx_profile(); match.rx_mask = expected_pending = bitmaps[i];
        registers[0x28 / 4] = 0xffff & ~bitmaps[i];
        struct exynos_mbox *b = open_rx();
        struct mbox_client tx_client = {.dev = &target.dev, .knows_txdone = true};
        assert(__mbox_bind_client(&b->mbox->chans[0], &tx_client) == 0);
        assert(__mbox_bind_client(&b->mbox->chans[16], &rx_client) == -EBUSY);
        mbox_free_channel(&b->mbox->chans[0]);
        assert(irq_depth == 0 && irq_enables == 1 && !irq_disables);
        struct exynos_mbox_msg msg = {.chan_id = 2, .chan_type = 0};
        sent(&b->mbox->chans[15], &msg, 0);
        registers[0x2c / 4] = bitmaps[i];
        assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
        assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
        assert(received == 2 && registers[0x24 / 4] == bitmaps[i] && !faults);
        assert(registers[0x28 / 4] == (0xffff & ~bitmaps[i]));
        cleanup(); cases++;
    }
}

static void *run_irq_thread(void *data)
{
    pthread_mutex_lock(&irq_coord); irq_active++; pthread_mutex_unlock(&irq_coord);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
    pthread_mutex_lock(&irq_coord); irq_active--; pthread_cond_broadcast(&irq_condition);
    pthread_mutex_unlock(&irq_coord);
    return NULL;
}

static void *run_free(void *data)
{
    if (data) mbox_free_channel(data); else cleanup();
    pthread_mutex_lock(&irq_coord); free_completed = true;
    pthread_cond_broadcast(&irq_condition); pthread_mutex_unlock(&irq_coord);
    return NULL;
}

static void shutdown_races(void)
{
    for (unsigned destroy = 0; destroy < 2; destroy++)
        for (unsigned phase = 0; phase < 2; phase++) {
            rx_profile(); struct exynos_mbox *b = open_rx();
            struct mbox_chan *rx = &b->mbox->chans[16];
            stall_phase = phase; registers[0x2c / 4] = BIT(3);
            assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
            pthread_t irq_worker, freeing;
            assert(!pthread_create(&irq_worker, NULL, run_irq_thread, NULL));
            pthread_mutex_lock(&irq_coord);
            while (!callback_waiting) pthread_cond_wait(&irq_condition, &irq_coord);
            pthread_mutex_unlock(&irq_coord);
            assert(!pthread_create(&freeing, NULL, run_free, destroy ? NULL : rx));
            pthread_mutex_lock(&irq_coord);
            while (!sync_waiting) pthread_cond_wait(&irq_condition, &irq_coord);
            assert(!free_completed && rx->cl == &rx_client && held && registered);
            release_callback = true; pthread_cond_broadcast(&irq_condition);
            pthread_mutex_unlock(&irq_coord);
            assert(!pthread_join(irq_worker, NULL) && !pthread_join(freeing, NULL));
            assert(free_completed && !module_refs && irq_depth == 1);
            assert(received == phase + 1 && writes == phase);
            if (!destroy) {
                unsigned old_reads = reads;
                assert(!rx->cl && irq_top(80, irq_data) == IRQ_NONE && reads == old_reads);
                cleanup();
            }
            cases++;
        }
}

static void failures(void)
{
    for (unsigned mode = 0; mode < 6; mode++) {
        rx_profile();
        if (mode < 3) fail_alloc = mode + 1;
        if (mode == 3) fail_map = 1;
        if (mode == 4) fail_clock = 1;
        if (mode == 5) no_match = true;
        int expected = mode < 3 ? -ENOMEM : mode == 3 ? -EBUSY : mode == 4 ? -EIO : -ENODEV;
        assert(exynos_mbox_probe(&target) == expected && !irq_requests && !writes);
        cleanup(); cases++;
    }
    for (unsigned mode = 0; mode < 4; mode++) {
        rx_profile();
        if (mode == 0) fail_resource = true;
        if (mode == 1) mmio_resource.start++;
        if (mode == 2) mmio_resource.end = mmio_resource.start - 1;
        if (mode == 3) mmio_resource.end = mmio_resource.start + 0x42;
        assert(exynos_mbox_probe(&target) == -EINVAL);
        assert(!allocations && !maps && !reads && !writes);
        cleanup(); cases++;
    }
    for (unsigned mode = 0; mode < 4; mode++) {
        rx_profile();
        if (mode == 0) fail_irq_lookup = 1;
        if (mode == 1) fail_irq = 1;
        if (mode == 2) fail_register = 1;
        if (mode == 3) fail_rx_action = true;
        int expected = mode == 0 ? -ENXIO : mode == 3 ? -ENOSPC : -EBUSY;
        assert(exynos_mbox_probe(&target) == expected && !writes && !irq_enables);
        cleanup(); cases++;
    }
    rx_profile(); mmio_resource.end = mmio_resource.start + 0x43;
    struct exynos_mbox *b = open_rx();
    struct of_phandle_args sp = {.args_count = 0};
    assert(IS_ERR(exynos_mbox_of_xlate(b->mbox, &sp)));
    sp.args_count = 1; sp.args[0] = 17;
    assert(IS_ERR(exynos_mbox_of_xlate(b->mbox, &sp)));
    sp.args[0] = 0;
    assert(exynos_mbox_of_xlate(b->mbox, &sp) == &b->mbox->chans[0]);
    struct exynos_mbox_msg msg = {.chan_id = 2, .chan_type = 0};
    unsigned old_reads = reads;
    sent(&b->mbox->chans[16], &msg, -EOPNOTSUPP);
    assert(!writes && reads == old_reads);
    cleanup(); cases++;
    rx_profile(); assert(exynos_mbox_probe(&target) == 0); b = target.dev.driver_data;
    rx_client = (struct mbox_client){.dev = &target.dev};
    assert(__mbox_bind_client(&b->mbox->chans[16], &rx_client) == -EINVAL);
    assert(!irq_enables && !module_refs && !b->mbox->chans[16].cl);
    rx_client.rx_callback = receive;
    assert(__mbox_bind_client(&b->mbox->chans[16], &rx_client) == 0);
    cleanup(); cases++;
}

static void client_result_cases(void)
{
    rx_profile(); struct exynos_mbox *b = open_rx();
    omit_phase = EXYNOS_MBOX_RX_PENDING; registers[0x2c / 4] = BIT(3);
    assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
    assert(writes == 0 && received == 1 && faults == 1 && irq_depth == 1);
    assert(registers[0x2c / 4] == BIT(3));
    struct exynos_mbox_msg msg = {.chan_id=2,.chan_type=0};
    sent(&b->mbox->chans[0], &msg, -ESHUTDOWN);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED && faults == 1);
    cleanup(); cases++;
    rx_profile(); b = open_rx();
    client_error = -EIO; error_phase = EXYNOS_MBOX_RX_RESCAN;
    registers[0x2c / 4] = BIT(3);
    assert(irq_top(80, irq_data) == IRQ_WAKE_THREAD);
    assert(irq_bottom(80, irq_data) == IRQ_HANDLED);
    assert(writes == 1 && received == 2 && faults == 1 && irq_depth == 1);
    assert(registers[0x2c / 4] == 0);
    sent(&b->mbox->chans[0], &msg, -ESHUTDOWN);
    cleanup(); cases++;
}

static void client_result_matrix(void)
{
    const u32 bitmaps[] = {BIT(0),BIT(3),BIT(15),0xb868,0xfffb};
    const int replies[] = {0,-EIO,-EINVAL,-EINPROGRESS,-ESHUTDOWN,1,INT32_MAX,INT32_MIN};
    for (unsigned map = 0; map < 5; map++)
        for (unsigned phase = 0; phase < 2; phase++)
            for (unsigned mode = 0; mode < 9; mode++) {
                rx_profile(); match.rx_mask = expected_pending = bitmaps[map];
                registers[0x28 / 4] = 0xffff & ~match.rx_mask;
                struct exynos_mbox *b = open_rx();
                mutate_notification = mutate_fault = true;
                if (mode < 8) { error_phase = phase; client_error = replies[mode]; }
                else omit_phase = phase;
                bool failed = mode == 8 || replies[mode] != 0;
                bool acked = !failed || phase == EXYNOS_MBOX_RX_RESCAN;
                registers[0x2c / 4] = bitmaps[map] | BIT(2);
                assert(irq_top(80,irq_data) == IRQ_WAKE_THREAD);
                assert(irq_bottom(80,irq_data) == IRQ_HANDLED);
                assert(received == (failed && !phase ? 1 : 2));
                assert(faults == failed && irq_depth == failed && writes == acked);
                assert(registers[0x2c / 4] == (acked ? BIT(2) : (bitmaps[map] | BIT(2))));
                assert(registers[0x28 / 4] == (0xffff & ~bitmaps[map]));
                assert(event_count == received + failed);
                assert(events[0] == EXYNOS_MBOX_RX_PENDING);
                if (acked) assert(events[1] == EXYNOS_MBOX_RX_RESCAN);
                if (failed) {
                    assert(events[event_count-1] == EXYNOS_MBOX_RX_FAULT);
                    struct exynos_mbox_msg tx = {.chan_id=2,.chan_type=0};
                    sent(&b->mbox->chans[0],&tx,-ESHUTDOWN);
                    unsigned old_reads=reads;
                    omit_phase = error_phase = -1;
                    assert(irq_top(80,irq_data) == IRQ_NONE && reads == old_reads);
                    assert(irq_bottom(80,irq_data) == IRQ_HANDLED && faults == 1);
                    mbox_free_channel(&b->mbox->chans[16]);
                    assert(__mbox_bind_client(&b->mbox->chans[16],&rx_client) == -ESHUTDOWN);
                }
                cleanup(); cases++;
            }
    for (unsigned phase = 0; phase < 2; phase++) {
        rx_profile(); open_rx(); tx_fault_phase = phase;
        registers[0x2c/4] = BIT(3);
        assert(irq_top(80,irq_data) == IRQ_WAKE_THREAD);
        assert(irq_bottom(80,irq_data) == IRQ_HANDLED);
        assert(received == phase+1 && faults == 1 && irq_depth == 1);
        assert(writes == phase && events[event_count-1] == EXYNOS_MBOX_RX_FAULT);
        assert(irq_bottom(80,irq_data) == IRQ_HANDLED && faults == 1);
        cleanup(); cases++;
    }
}

static void fault_shutdown_races(void)
{
    for (unsigned destroy=0; destroy<2; destroy++)
        for (unsigned phase=0; phase<2; phase++) {
            rx_profile(); struct exynos_mbox *b=open_rx();
            struct mbox_chan *rx=&b->mbox->chans[16];
            stall_phase=EXYNOS_MBOX_RX_FAULT; error_phase=phase; client_error=-EIO;
            registers[0x2c/4]=BIT(3);
            assert(irq_top(80,irq_data)==IRQ_WAKE_THREAD);
            pthread_t irq_worker,freeing;
            assert(!pthread_create(&irq_worker,NULL,run_irq_thread,NULL));
            pthread_mutex_lock(&irq_coord);
            while (!callback_waiting) pthread_cond_wait(&irq_condition,&irq_coord);
            pthread_mutex_unlock(&irq_coord);
            assert(!pthread_create(&freeing,NULL,run_free,destroy?NULL:rx));
            pthread_mutex_lock(&irq_coord);
            while (!sync_waiting) pthread_cond_wait(&irq_condition,&irq_coord);
            assert(!free_completed && rx->cl==&rx_client && held && registered);
            release_callback=true; pthread_cond_broadcast(&irq_condition);
            pthread_mutex_unlock(&irq_coord);
            assert(!pthread_join(irq_worker,NULL) && !pthread_join(freeing,NULL));
            assert(free_completed && !module_refs && irq_depth==1);
            assert(received==phase+1 && writes==phase && faults==1);
            if (!destroy) { assert(!rx->cl); cleanup(); }
            cases++;
        }
}

int main(void)
{
    client_result_cases(); client_result_matrix(); fault_shutdown_races(); basic_cases(); masks_and_status(); clear_races(); aggregate_routing(); shutdown_races(); failures();
    printf("Exynos RX lifecycle: %u cases passed\n", cases);
    return 0;
}
