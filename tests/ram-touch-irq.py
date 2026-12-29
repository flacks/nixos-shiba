# SPDX-License-Identifier: GPL-2.0-only
"""Berlin-D SPI and edge fixtures used by ram-touch-consumer.py."""

cases = [
    'ok-limit', 'ok-last-second', 'missing', 'trigger', 'busy', 'pending',
    'ok-pending', 'pending-request', 'pending-twice', 'pending-error', 'pending-wait',
    'ok-pending-idle', 'pending-idle-header', 'pending-idle-contact',
    'pending-idle-ack', 'pending-idle-twice', 'pending-idle-wait',
    'ok-type-change', 'hover',
    'ok-gaps', 'ok-skip-limit', 'skip-overflow', 'skip-deadline', 'skip-release',
    'layout-size', 'layout-sum', 'layout-array', 'layout-tail', 'layout-address',
    'layout-header', 'layout-contact', 'wait', 'wait-release', 'deadline',
    'uptime', 'overflow', 'status', 'request', 'header', 'multi', 'empty',
    'contact', 'stylus', 'finger', 'changed', 'release', 'clear-byte', 'clear-rx',
]
cases.extend(f'{kind}-{i}' for kind in ('short', 'error', 'status', 'skipped')
             for i in range(1, 9))

fixture = r"""
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define get_unaligned_le32(p) (get_unaligned_le16(p) | (unsigned)get_unaligned_le16((p)+2) << 16)
typedef int irqreturn_t;
#define IRQ_HANDLED 1
#define IRQ_TYPE_EDGE_FALLING 2
#define IRQF_TRIGGER_FALLING 2
#define IRQF_NO_AUTOEN 4
#define IRQ_DISABLE_UNLAZY 8
struct completion { unsigned done; };
#define DECLARE_COMPLETION_ONSTACK(name) struct completion name = {0}
#undef jiffies
static unsigned long ticks = -200UL, deadline_ms;
#define jiffies ticks
#define time_after_eq(a,b) ((long)((a) - (b)) >= 0)
static irqreturn_t (*handler)(int, void *);
static struct completion *token;
static bool unlazy, enabled, ready, success, injected, need_clear, released;
static unsigned chunks, frames, clears, interrupts, operations, registrations, freed;
static unsigned early_edges, early_reads, early_clears, skipped;
static bool quiet;

static bool inject(const char *name)
{
    if (strcmp(scenario, name))
        return false;
    injected = true;
    return true;
}
/* Match the handset totals with synthetic data and three empty IRQs. */
static bool handset_tap(void)
{
    return !strcmp(scenario, "irq-ok-pending-idle");
}
static unsigned irq_get_trigger_type(int irq)
{
    assert(irq == 89 && identities == 3 && !chunks);
    return inject("irq-trigger") ? 1 : IRQ_TYPE_EDGE_FALLING;
}
static noinline int request_irq(int irq, irqreturn_t (*cb)(int, void *), unsigned flags,
                       const char *name, void *data)
{
    assert(irq == 89 && flags == (IRQF_TRIGGER_FALLING | IRQF_NO_AUTOEN));
    assert(!strcmp(name, "shiba-ram-tap") && !handler && cb && data);
    assert(chunks == 4 && !registrations && !injected);
    if (inject("irq-busy"))
        return -EBUSY;
    ++registrations;
    handler = cb;
    token = data;
    return 0;
}
static void irq_set_status_flags(int irq, unsigned flags)
{
    assert(irq == 89 && flags == IRQ_DISABLE_UNLAZY && handler && !enabled && !unlazy);
    unlazy = true;
}
static void enable_irq(int irq)
{
    assert(irq == 89 && handler && unlazy && !enabled);
    enabled = true;
}
static void disable_irq(int irq)
{
    assert(irq == 89 && handler && unlazy && enabled && reset.raw);
    enabled = false;
}
static void irq_clear_status_flags(int irq, unsigned flags)
{
    assert(irq == 89 && flags == IRQ_DISABLE_UNLAZY && handler && !enabled && unlazy);
    unlazy = false;
}
static void free_irq(int irq, void *data)
{
    assert(irq == 89 && handler && !unlazy && !enabled && data == token);
    assert(reset.raw && avdd.enabled && vddio.enabled);
    handler = NULL;
    token = NULL;
    ++freed;
}
static void complete(void *p)
{
    assert(p == token && !token->done && current == &other);
    ++token->done;
}
static unsigned long wait_for_completion_timeout(struct completion *edge, unsigned long ms)
{
    assert(handler && enabled && unlazy && edge == token && !edge->done);
    assert(!injected && !need_clear && !released && frames + skipped == interrupts);
    if (!ready) {
        assert(ms == 100 && !frames && !quiet && early_edges == early_reads);
        ticks += ms;
        now += ms * NSEC_PER_MSEC;
        deadline_ms = ticks + 35000;
        if (!strstr(scenario, "pending") || (early_edges && !inject("irq-pending-twice") &&
                                            !inject("irq-pending-idle-twice"))) {
            quiet = true;
            return 0;
        }
        ++early_edges;
    } else {
        assert(ms && ms <= 35000 && ticks + ms == deadline_ms && interrupts < 256);
        if (inject("irq-wait") || inject("irq-pending-wait") || inject("irq-pending-idle-wait") ||
            (skipped && inject("irq-skip-release")) ||
            (frames && inject("irq-wait-release"))) {
            ticks += ms;
            now += ms * NSEC_PER_MSEC;
            return 0;
        }
        ticks += 10;
        now += 10 * NSEC_PER_MSEC;
        if (inject("irq-uptime"))
            now = EXPIRED_NS;
        if (!strcmp(scenario, "irq-ok-last-second"))
            now = EXPIRED_NS - NSEC_PER_SEC;
    }
    if (ready)
        ++interrupts;
    current = &other;
    assert(handler(89, edge) == IRQ_HANDLED && edge->done == 1);
    current = &pid1;
    --edge->done;
    return 1;
}

static void checksum(u8 *data, unsigned size)
{
    unsigned sum = 0;
    for (unsigned i = 0; i < size - 2; ++i)
        sum += data[i];
    data[size - 2] = sum;
    data[size - 1] = sum >> 8;
}
static void layout(u8 *reply, unsigned index)
{
    u8 info[199] = {199};
    /* Follow the real driver's packed layout independently of the RAM parser. */
    unsigned pos = sizeof(__le16) + sizeof(struct goodix_berlin_ic_info_version) +
                   sizeof(struct goodix_berlin_ic_info_feature) + 4;
    for (unsigned i = 1; i <= 5; ++i) {
        info[pos] = i;
        pos += 1 + 2 * i;
    }
    const unsigned address = pos + offsetof(struct goodix_berlin_ic_info_misc, touch_data_addr);
    const unsigned header = pos + offsetof(struct goodix_berlin_ic_info_misc, touch_data_head_len);
    const unsigned point = pos + offsetof(struct goodix_berlin_ic_info_misc, point_struct_len);
    memcpy(info + address, (const u8[]){8, 3, 1, 0}, 4);
    info[header] = sizeof(struct goodix_berlin_header);
    info[point] = 14;
    if (inject("irq-layout-size")) info[0]--;
    if (inject("irq-layout-array")) info[32] = 255;
    if (inject("irq-layout-tail")) info[56] = 55;
    if (inject("irq-layout-address")) info[address + 3] = 1;
    if (inject("irq-layout-header")) info[header]++;
    if (inject("irq-layout-contact")) info[point]--;
    checksum(info, sizeof(info));
    if (inject("irq-layout-sum")) info[198] ^= 1;
    memcpy(reply, info + index * 50, index == 3 ? 49 : 50);
}
static void frame(u8 *data)
{
    bool down = frames == 1 || !strcmp(scenario, "irq-overflow") ||
                (handset_tap() && frames < 40) ||
                (!strcmp(scenario, "irq-ok-type-change") && frames == 2) ||
                (!strcmp(scenario, "irq-ok-limit") && frames < 256);
    if (frames == 2 && inject("irq-changed"))
        down = true;
    if (inject("irq-empty"))
        down = false;
    data[0] = inject("irq-status") ? 2 : inject("irq-request") ? 0xc0 : 0x80;
    data[2] = inject("irq-multi") ? 2 : down;
    checksum(data, 8);
    if (inject("irq-header") || (!down && inject("irq-release")))
        data[7] ^= 1;
    if (down) {
        data[8] = inject("irq-stylus") ? 3 : inject("irq-hover") ? 1 :
                  inject("irq-finger") ? 0xa0 :
                  frames == 2 && !strcmp(scenario, "irq-changed") ? 0x20 : 0x90;
        if (handset_tap())
            data[8] |= 2;
        if (!strcmp(scenario, "irq-ok-type-change") && frames == 1)
            data[8] |= 15;
        memset(data + 9, 0x7e, 13);
        checksum(data + 8, 16);
        if (inject("irq-contact")) data[23] ^= 1;
    } else {
        released = true;
    }
    need_clear = !injected;
}
static bool transfer_fault(const char *kind)
{
    char name[32];
    snprintf(name, sizeof(name), "irq-%s-%u", kind, operations);
    return inject(name);
}
static int tap_transfer(struct spi_message *msg, struct spi_transfer *xfer)
{
    assert(wakes == 2 && identities == 3 && current == &pid1);
    bool info = chunks < 4;
    bool clear = !info && need_clear;
    unsigned address = info ? 0x10070 + chunks * 50 : 0x10308;
    unsigned size = info ? (chunks == 3 ? 49 : 50) : 38;
    if (info) {
        assert(!ready && !handler);
    } else if (!ready) {
        assert(enabled && !injected && early_reads == clear && !early_clears && early_edges == 1);
    } else {
        assert(ready && enabled && !injected && interrupts == clears + skipped + 1);
        assert(frames == clears + clear);
    }
    if (clear) {
        const u8 ack[] = {0xf0, 0, 1, 3, 8, 0};
        assert(xfer->len == sizeof(ack) && !xfer->rx_buf && !memcmp(buffer, ack, sizeof(ack)));
    } else {
        u8 request[58] = {0xf1, 0, address >> 16, address >> 8, address, 255, 255, 255};
        assert(xfer->len == size + 8 && xfer->rx_buf == buffer + xfer->len);
        assert(!memcmp(buffer, request, xfer->len));
    }
    ++operations;
    current = &other;
    struct spi_message copy = *msg;
    assert(!shiba_ram_spi_message(&copy));
    if (clear && (inject("irq-clear-byte") || inject("irq-clear-rx"))) {
        if (!strcmp(scenario, "irq-clear-byte")) buffer[5] = 1;
        else xfer->rx_buf = buffer + 6;
        assert(!shiba_ram_spi_message(msg));
        current = &pid1;
        return -EOPNOTSUPP;
    }
    bool skip = transfer_fault("skipped");
    if (!skip)
        assert(shiba_ram_spi_message(msg) && !shiba_ram_spi_message(msg));
    current = &pid1;
    msg->actual_length = xfer->len - transfer_fault("short");
    msg->status = transfer_fault("status") ? -EIO : 0;
    if (transfer_fault("error"))
        return -EIO;
    if (info) {
        layout(buffer + xfer->len + 8, chunks++);
    } else if (!ready && clear) {
        ++early_clears;
        need_clear = false;
        if (inject("irq-pending-idle-ack"))
            return -EIO;
    } else if (!ready) {
        u8 *reply = buffer + xfer->len + 8;
        ++early_reads;
        if (inject("irq-pending-error"))
            return -EIO;
        /* Only the status byte is defined when no event is present. */
        memset(reply, 0xa5, size);
        reply[0] = inject("irq-pending") ? 0x80 : inject("irq-pending-request") ? 0x40 :
                   strstr(scenario, "pending-idle") ? 0x82 : 0;
        if (reply[0]) {
            reply[2] = inject("irq-pending-idle-contact") ? 1 : 0;
            checksum(reply, 8);
            if (inject("irq-pending-idle-header"))
                reply[7] ^= 1;
            need_clear = !injected;
        }
    } else if (clear) {
        ++clears;
        need_clear = false;
        if (inject("irq-deadline"))
            ticks = deadline_ms;
        if (clears == 256)
            inject("irq-overflow");
    } else if ((!strcmp(scenario, "irq-ok-gaps") && (interrupts == 1 || interrupts == 3)) ||
               (handset_tap() && (interrupts == 4 || interrupts == 15 || interrupts == 32)) ||
               (!strcmp(scenario, "irq-ok-skip-limit") && interrupts <= 254) ||
               (!strcmp(scenario, "irq-skip-release") && frames) ||
               !strcmp(scenario, "irq-skip-deadline") || !strcmp(scenario, "irq-skip-overflow")) {
        u8 *reply = buffer + xfer->len + 8;
        memset(reply, 0xff, size);
        reply[0] = 0;
        ++skipped;
        if (inject("irq-skip-deadline"))
            ticks = deadline_ms;
        if (skipped == 256)
            inject("irq-skip-overflow");
    } else {
        ++frames;
        frame(buffer + xfer->len + 8);
    }
    return 0;
}
static void tap_log(const char *line)
{
    assert(wakes == 2 && identities == 3 && !injected && !success && reset.raw);
    if (!ready) {
        assert(quiet && early_reads == early_edges && enabled && !frames && !clears);
        assert(early_reads == (strstr(scenario, "pending") != NULL));
        assert(early_clears == (strstr(scenario, "pending-idle") != NULL));
        assert(!strcmp(line, early_clears ? "tap ready step=2 empty=0 idle=1\n" :
                             early_reads ? "tap ready step=2 empty=1 idle=0\n" :
                                           "tap ready step=2 empty=0 idle=0\n"));
        ready = true;
    } else {
        char wanted[80];
        bool changed = !strcmp(scenario, "irq-ok-type-change");
        unsigned type = changed ? 15 : handset_tap() ? 2 : 0;
        unsigned gaps = !strcmp(scenario, "irq-ok-gaps") ? 2 :
                        !strcmp(scenario, "irq-ok-skip-limit") ? 254 : handset_tap() ? 3 : 0;
        unsigned expected = !strcmp(scenario, "irq-ok-limit") ? 256 :
                            changed ? 3 : handset_tap() ? 40 : 2;
        assert(skipped == gaps && frames == expected && frames == clears);
        snprintf(wanted, sizeof(wanted), "tap step=2 frames=%u skipped=%u type=%u press=1 release=1\n",
                 frames, skipped, type);
        assert(!strcmp(line, wanted) && freed == 1 && released && !need_clear);
        success = true;
    }
}
"""
