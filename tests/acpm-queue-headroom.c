/* Actual admission/publication functions, modeled hardware and completion. */
static void configure(unsigned headroom, unsigned q, unsigned front,
                      unsigned rx_front, unsigned tx_rear)
{
    acpm.rx_headroom = headroom;
    channel.qlen = q;
    memory[0] = front;
    memory[2] = rx_front;
    memory[1] = tx_rear;
}

static void exhaustive_admission(void)
{
    for (unsigned h = 1; h <= 2; h++)
        for (unsigned q = 0; q <= 16; q++)
            for (unsigned front = 0; front < (q ? q : 1); front++)
                for (unsigned rx = 0; rx < (q ? q : 1); rx++)
                    for (unsigned rear = 0; rear < (q ? q : 1); rear++) {
                        struct acpm_xfer x = reset();
                        configure(h, q, front, rx, rear);
                        if (q <= h) {
                            rejected(&x, -EINVAL);
                            assert(!reads);
                            continue;
                        }
                        /* Wide independent reference formula; no wrapped-index reuse. */
                        unsigned rx_guard = ((uint64_t)front + h) % q;
                        unsigned tx_next = ((uint64_t)front + 1) % q;
                        if (rx == rx_guard || rear == tx_next) {
                            rejected(&x, -ETIMEDOUT);
                            assert(memory[0] == front);
                            assert(reads == (rx == rx_guard ? 5U : 6U));
                        } else {
                            accepted(&x);
                            assert(reads == 3);
                        }
                    }
}

static void scripted_observations(void)
{
    for (unsigned h = 1; h <= 2; h++)
        for (unsigned q = h + 1; q <= 16; q++)
            for (unsigned front = 0; front < q; front++)
                for (unsigned pos = 1; pos <= 2; pos++) {
                    unsigned next = (front + 1) % q;
                    unsigned guard = ((uint64_t)front + h) % q;
                    unsigned blocked = pos == 1 ? next : guard;
                    for (unsigned outcome = 0; outcome < 4; outcome++) {
                        struct acpm_xfer x = reset();
                        configure(h, q, front, (guard + 1) % q, (next + 1) % q);
                        script_addr = &memory[pos];
                        script_values[0] = script_values[1] = blocked;
                        const u32 results[] = {(blocked + 1) % q, q, q + 1, UINT32_MAX};
                        script_values[2] = results[outcome];
                        script_len = 3;
                        if (outcome)
                            rejected(&x, -EIO);
                        else
                            accepted(&x);
                        assert(script_pos == 3);
                    }
                    /* Invalid from the first observation also rejects before publication. */
                    const u32 bad[] = {q, q + 1, UINT32_MAX};
                    for (unsigned j = 0; j < 3; j++) {
                        struct acpm_xfer x = reset();
                        configure(h, q, front, (guard + 1) % q, (next + 1) % q);
                        memory[pos] = bad[j];
                        rejected(&x, -EIO);
                    }
                }
}

static void three_entry_exchanges(void)
{
    struct acpm_xfer x = reset();
    configure(2, 3, 0, 0, 0);
    for (unsigned round = 0; round < 9; round++) {
        unsigned old = memory[0];
        assert(acpm_do_xfer(&handle, &x) == 0);
        assert(memory[0] == (old + 1) % 3);
        unsigned p = prepares, d = doorbells, w = writes, c = copies;
        /* Firmware has not advanced: a second outstanding request is blocked. */
        assert(acpm_do_xfer(&handle, &x) == -ETIMEDOUT);
        assert(prepares == p && doorbells == d && writes == w && copies == c);
        /* Model one consumed request and its response-front progression. */
        memory[1] = memory[2] = memory[0];
        cases += 2;
    }
}

static void large_wrapped_index(void)
{
    /* Pure queue-index arithmetic; this is not an admitted SRAM geometry. */
    const unsigned q = UINT32_MAX;
    for (unsigned front = q - 3; front < q; front++) {
        unsigned next = ((uint64_t)front + 1) % q;
        unsigned guard = ((uint64_t)front + 2) % q;
        reset(); configure(2, q, front, guard, (next + 1) % q);
        assert(acpm_wait_for_queue_slots(&channel, next) == -ETIMEDOUT);
        assert(!prepares && !writes && !copies && !doorbells);
        cases++;
        reset(); configure(2, q, front, (guard + 1) % q, next);
        assert(acpm_wait_for_queue_slots(&channel, next) == -ETIMEDOUT);
        cases++;
        reset(); configure(2, q, front, (guard + 1) % q, (next + 1) % q);
        assert(acpm_wait_for_queue_slots(&channel, next) == 0);
        assert(reads == 2);
        cases++;
    }
}

int main(void)
{
    assert(acpm_gs101.rx_headroom == 1);
    cases++;
    exhaustive_admission();
    scripted_observations();
    three_entry_exchanges();
    large_wrapped_index();
    printf("%u ACPM headroom cases passed\n", cases);
    return 0;
}
