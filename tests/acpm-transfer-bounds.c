#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>

typedef uint32_t u32;
typedef uint8_t u8;
#define __iomem
#define ACPM_PROTOCOL_SEQNUM 0x003f0000U
#define ACPM_TX_TIMEOUT_US 500000
#define ACPM_SEQNUM_MAX 64
#define ACPM_POLL_TIMEOUT_US 100000
#define FIELD_PREP(mask, value) (((value) << __builtin_ctz(mask)) & (mask))
#define dev_err_ratelimited(...) diagnostic()
#define WARN_ON_ONCE(c) warn_on_once(c)
static bool test_bit(unsigned n, const unsigned long *p) { return !!(__atomic_load_n(p, __ATOMIC_RELAXED) & (1UL << n)); }
static bool test_and_set_bit_lock(unsigned n, unsigned long *p) { return !!(__atomic_fetch_or(p, 1UL << n, __ATOMIC_ACQUIRE) & (1UL << n)); }
static void clear_bit_unlock(unsigned n, unsigned long *p) { __atomic_fetch_and(p, ~(1UL << n), __ATOMIC_RELEASE); }
static unsigned long find_next_zero_bit(const unsigned long *p, unsigned long size, unsigned long start)
{ while (start < size && test_bit(start, p)) start++; return start; }
static unsigned long find_first_zero_bit(const unsigned long *p, unsigned long size) { return find_next_zero_bit(p,size,0); }
#define smp_load_acquire(p) completed_load(p)
typedef uint64_t ktime_t;
static _Atomic ktime_t fake_time;
static ktime_t ktime_get(void) { return fake_time++; }
static ktime_t ktime_add_us(ktime_t now, unsigned us) { return now + us; }
static bool ktime_before(ktime_t a, ktime_t b) { return a < b; }
static void (*poll_delay_hook)(void);
static void udelay(unsigned us) { fake_time += us; if (poll_delay_hook) { void (*hook)(void) = poll_delay_hook; poll_delay_hook = NULL; hook(); } }
#define FIELD_GET(mask, value) (((value) & (mask)) >> __builtin_ctz(mask))
#define EXYNOS_MBOX_CHAN_TYPE_DOORBELL 0
#define BIT(n) (1U << (n))
struct mutex { pthread_mutex_t native; };
typedef struct mutex raw_spinlock_t;
static _Thread_local bool irq_disabled, callback_context;
static _Thread_local unsigned atomic_locks, mutex_locks;
static void (*rx_unlock_hook)(void);
static void diagnostic(void) { assert(!irq_disabled); }
static bool warn_on_once(bool c) { diagnostic(); return c; }
static _Thread_local struct mutex *held[8];
static _Thread_local unsigned held_count;
static struct mutex *lock_guard(struct mutex *p)
{ assert(!irq_disabled && !callback_context); mutex_locks++; assert(held_count < 8); assert(!pthread_mutex_lock(&p->native)); held[held_count++] = p; return p; }
static void unlock_guard(struct mutex **p)
{ if (*p) { assert(held_count && held[--held_count] == *p); assert(!pthread_mutex_unlock(&(*p)->native)); *p = NULL; } }
#define JOIN_(a, b) a##b
#define JOIN(a, b) JOIN_(a, b)
#define guard(kind) guard_##kind
#define guard_mutex struct mutex * __attribute__((cleanup(unlock_guard))) JOIN(locked_, __COUNTER__) = lock_guard
#define scoped_guard(kind, p) scoped_guard_##kind(p)
#define scoped_guard_mutex(p) for (struct mutex * __attribute__((cleanup(unlock_guard))) locked = lock_guard(p); locked; unlock_guard(&locked))
static bool current_holds(struct mutex *p)
{ for (unsigned i = 0; i < held_count; i++) if (held[i] == p) return true; return false; }
static void mutex_lock(struct mutex *p) { (void)lock_guard(p); }
static void mutex_unlock(struct mutex *p) { unlock_guard(&p); }
#define raw_spin_lock_irqsave(p, flags) do { \
    (flags) = irq_disabled; irq_disabled = true; atomic_locks++; \
    assert(held_count < 8); assert(!pthread_mutex_lock(&(p)->native)); held[held_count++] = (p); \
} while (0)
#define raw_spin_unlock_irqrestore(p, flags) do { \
    struct mutex *spin = (p); unlock_guard(&spin); irq_disabled = (flags); if (rx_unlock_hook) rx_unlock_hook(); \
} while (0)
#define DEFINE_LOCK_GUARD_1(name, type, acquire, release, ...) \
    typedef struct { type *lock; __VA_ARGS__; } class_##name##_t; \
    static class_##name##_t class_##name##_constructor(type *lock) { \
        class_##name##_t value = { .lock = lock }; class_##name##_t *_T = &value; \
        acquire; return value; } \
    static void class_##name##_destructor(class_##name##_t *_T) { \
        if (_T->lock) { release; _T->lock = NULL; } }
#define guard_acpm_rx class_acpm_rx_t __attribute__((cleanup(class_acpm_rx_destructor))) JOIN(rx_guard_, __COUNTER__) = class_acpm_rx_constructor
#define scoped_guard_acpm_rx(p) for (class_acpm_rx_t __attribute__((cleanup(class_acpm_rx_destructor))) rx_guard = class_acpm_rx_constructor(p); rx_guard.lock; class_acpm_rx_destructor(&rx_guard))
#define lockdep_assert_held(p) assert(current_holds(p))
#define smp_store_release(p, value) __atomic_store_n(p, (value), __ATOMIC_RELEASE)
#define dev_err(dev, ...) ((void)(dev))
#define IS_ERR_OR_NULL(p) (!(p))
#define IS_ERR(p) false
#define PTR_ERR(p) (-EIO)

struct device { int unused; };
struct mbox_client { struct device *dev; bool knows_txdone; };
/* ACTUAL MESSAGE */
struct acpm_queue { void *rear, *front, *base; };
struct acpm_rx_data { u32 *cmd; size_t cmdcnt, rxcnt; bool completed; };
struct acpm_chan;
struct acpm_info;
struct acpm_handle { struct acpm_info *info; };
/* ACTUAL RX LIMITS */
struct acpm_info { int rx_error; raw_spinlock_t rx_atomic_lock; const struct acpm_rx_limits *rx_limits; struct acpm_chan *chans; unsigned num_chans; struct device *dev; u8 rx_headroom;
    /* Direct INTGR doorbell (Zuma): NULL keeps the mailbox path. */
    void *intgr; };
struct acpm_chan {
    struct acpm_info *acpm;
    struct acpm_queue tx, rx;
    unsigned qlen, mlen, id;
    bool poll_completion, admitted, transport_dead;
    unsigned tx_slots;
    struct exynos_mbox_msg mbox_msg;
    struct mbox_client cl;
    struct mutex tx_lock, rx_lock;
    raw_spinlock_t rx_atomic_lock;
    u8 seqnum;
    unsigned long bitmap_seqnum[1];
    void *chan;
    struct acpm_rx_data rx_data[64];
};
struct acpm_xfer { unsigned acpm_chan_id; size_t txcnt, rxcnt; const u32 *txd; u32 *rxd; };
#define handle_to_acpm_info(h) ((h)->info)

static u32 memory[256], cmd[16], reply[16], saved[64][16];
static struct acpm_info acpm;
static struct acpm_chan channel;
static struct acpm_handle handle;
static unsigned reads, writes, prepares, doorbells, waits, done, copies, cases;
static unsigned payload_reads;
static bool require_reset_lock, require_reply_lock, require_publish_lock;
static bool current_holds_rx(void);
static void (*queue_poll_hook)(void);
static void (*reply_copy_hook)(void);
static void (*completion_hook)(void);
static void (*payload_copy_hook)(void);
static bool completed_load(const bool *p)
{ if (completion_hook) { void (*hook)(void) = completion_hook; completion_hook = NULL; hook(); } return __atomic_load_n(p, __ATOMIC_ACQUIRE); }
static void *script_addr;
static u32 script_values[8];
static unsigned script_len, script_pos;
static int wait_error, send_error;
/* Index publication fault model; inactive for retained cases. */
static void *publication_index;
static bool drop_index_write, stale_index_read, index_written;
static u32 index_read_value;
static unsigned index_readbacks;


static void check_mmio(const void *p, size_t words)
{
    uintptr_t start = (uintptr_t)memory, address = (uintptr_t)p;
    assert(address >= start && address - start <= sizeof(memory));
    assert((address - start) % sizeof(u32) == 0);
    assert(words <= (sizeof(memory) - (address - start)) / sizeof(u32));
}

static u32 readl(const void *p)
{
    check_mmio(p, 1);
    reads++;
    if (p == publication_index && index_written) {
        assert(current_holds_rx() && irq_disabled);
        index_readbacks++;
        if (stale_index_read) return index_read_value;
    }
    if ((uintptr_t)p >= (uintptr_t)&memory[16])
        payload_reads++;
    if (p == script_addr && script_pos < script_len)
        return script_values[script_pos++];
    return *(const u32 *)p;
}

static void writel(u32 v, void *p)
{
    check_mmio(p, 1);
    if (require_publish_lock && p == channel.tx.front) assert(current_holds_rx() && irq_disabled);
    writes++;
    if (p == publication_index) {
        index_written = true;
        if (drop_index_write) return;
    }
    *(u32 *)p = v;
}

static void __iowrite32_copy(void *p, const u32 *v, size_t n)
{
    check_mmio(p, n);
    assert(n <= 16);
    if (require_publish_lock) assert(current_holds_rx() && irq_disabled);
    copies++;
    memcpy(p, v, n * sizeof(u32));
}

static void __ioread32_copy(u32 *v, const void *p, size_t n)
{
    check_mmio(p, n);
    assert(n <= 16);
    copies++;
    memcpy(v, p, n * sizeof(u32));
    if (payload_copy_hook) { void (*hook)(void) = payload_copy_hook; payload_copy_hook = NULL; hook(); }
}

#define readl_poll_timeout(addr, value, condition, delay, timeout) ({ \
    int result = -ETIMEDOUT; \
    for (unsigned attempt = 0; attempt < 4; attempt++) { \
        value = readl(addr); if (queue_poll_hook) { void (*hook)(void) = queue_poll_hook; queue_poll_hook = NULL; hook(); } \
        if (condition) { result = 0; break; } \
    } \
    result; \
})

static bool current_holds_rx(void);
static void *checked_memset(void *p, int value, size_t size)
{
    if (require_reset_lock && (uintptr_t)p >= (uintptr_t)saved &&
        (uintptr_t)p < (uintptr_t)(saved + 64)) assert(current_holds_rx());
    return memset(p, value, size);
}
static void *checked_memcpy(void *dst, const void *src, size_t size)
{
    if (require_reply_lock && dst == reply) assert(current_holds_rx());
    void *result = memcpy(dst, src, size);
    if (dst == reply && reply_copy_hook) { void (*hook)(void) = reply_copy_hook; reply_copy_hook = NULL; hook(); }
    return result;
}
#define memset checked_memset
#define memcpy checked_memcpy

/* ACTUAL RX GUARD */
static int acpm_prepare_xfer_locked(struct acpm_chan *ch, const struct acpm_xfer *x)
{ prepares++; return 0; }
static int acpm_prepare_xfer(struct acpm_chan *ch, const struct acpm_xfer *x)
{ return acpm_prepare_xfer_locked(ch, x); }

static int mbox_send_message(void *ch, void *msg)
{
    if (acpm.rx_limits) assert(!irq_disabled && !current_holds_rx());
    doorbells++;
    ((struct exynos_mbox_msg *)msg)->result = 0;
    return send_error;
}

static unsigned mbox_chan_tx_slots_available(void *ch) { assert(ch); return 20; }
static void mbox_free_channel(void *ch) { if (acpm.rx_limits) assert(!irq_disabled && !current_holds_rx()); }
static void *mbox_request_channel(struct mbox_client *cl, int i) { return &channel; }
static void mbox_client_txdone(void *ch, int error) { done++; }
static int acpm_dequeue_by_polling(struct acpm_chan *ch, const struct acpm_xfer *x);
static int acpm_wait_for_message_response(struct acpm_chan *ch, const struct acpm_xfer *x)
{
    waits++;
    return wait_error;
}

static bool current_holds_rx(void)
{
#ifdef HAS_RX_RETIREMENT
    return current_holds(acpm.rx_limits ? &acpm.rx_atomic_lock : &channel.rx_lock) && (!acpm.rx_limits || irq_disabled);
#else
    return current_holds(acpm.rx_limits ? &channel.rx_atomic_lock : &channel.rx_lock) && (!acpm.rx_limits || irq_disabled);
#endif
}
/* ACTUAL acpm_get_rx */
/* ACTUAL POLLING */
/* ACTUAL acpm_wait_for_queue_slots */
/* ACTUAL TRANSPORT HELPERS */
/* ACTUAL acpm_do_xfer */

static struct acpm_xfer reset(void)
{
    require_reset_lock = require_reply_lock = require_publish_lock = false; queue_poll_hook = reply_copy_hook = NULL; completion_hook = payload_copy_hook = rx_unlock_hook = poll_delay_hook = NULL;
    memset(memory, 0, sizeof(memory));
    static bool initialized;
    if (initialized) {
        assert(!pthread_mutex_destroy(&channel.tx_lock.native));
        assert(!pthread_mutex_destroy(&channel.rx_lock.native));
        assert(!pthread_mutex_destroy(&channel.rx_atomic_lock.native));
        assert(!pthread_mutex_destroy(&acpm.rx_atomic_lock.native));
    }
    memset(&channel, 0, sizeof(channel));
    assert(!pthread_mutex_init(&channel.tx_lock.native, NULL));
    assert(!pthread_mutex_init(&channel.rx_lock.native, NULL));
    assert(!pthread_mutex_init(&channel.rx_atomic_lock.native, NULL));
    assert(!pthread_mutex_init(&acpm.rx_atomic_lock.native, NULL));
    initialized = true; fake_time = 0;
    assert(!held_count && !irq_disabled && !callback_context);
    atomic_locks = mutex_locks = 0; acpm.rx_limits = NULL; acpm.rx_error = 0;
    channel.bitmap_seqnum[0] = (1UL << 63) - 1;
    memset(cmd, 0, sizeof(cmd));
    memset(reply, 0, sizeof(reply));
    memset(saved, 0, sizeof(saved));
    acpm.chans = &channel;
    acpm.num_chans = 1; acpm.rx_headroom = 1;
    acpm.intgr = NULL;
    handle.info = &acpm;
    channel.acpm = &acpm;
    channel.tx.front = &memory[0]; channel.tx.rear = &memory[1];
    channel.rx.front = &memory[2]; channel.rx.rear = &memory[3];
    channel.tx.base = &memory[16]; channel.rx.base = &memory[128];
    channel.qlen = 4; channel.mlen = 16; channel.poll_completion = true;
    channel.admitted = true;
    channel.chan = &channel; channel.tx_slots = 20;
    for (unsigned i = 0; i < 64; i++) {
        channel.rx_data[i].cmd = saved[i];
        channel.rx_data[i].cmdcnt = 16;
    }
    cmd[0] = 1U << 16;
    reads = writes = prepares = doorbells = waits = done = copies = 0;
    payload_reads = 0;
    script_addr = NULL; script_len = script_pos = 0;
    wait_error = send_error = 0;
    publication_index = NULL; drop_index_write = stale_index_read = index_written = false;
    index_read_value = index_readbacks = 0;
    return (struct acpm_xfer){ .acpm_chan_id = 0, .txcnt = 4, .rxcnt = 4, .txd = cmd, .rxd = reply };
}

static void rejected(struct acpm_xfer *x, int expected)
{
    assert(acpm_do_xfer(&handle, x) == expected);
    assert(prepares == 0 && doorbells == 0 && writes == 0 && copies == 0);
    cases++;
}

static void accepted(struct acpm_xfer *x)
{
    u32 front = memory[0];
    assert(acpm_do_xfer(&handle, x) == 0);
    assert(prepares == 1 && doorbells == 1 && writes == 1 && copies == 1);
    assert(done == 1 && waits == 1);
    assert(memory[0] == (front + 1) % channel.qlen);
    assert(!memcmp(&memory[16 + front * (channel.mlen / 4)], cmd, x->txcnt * 4));
    cases++;
}

static void invalid_rx(unsigned front, unsigned rear)
{
    struct acpm_xfer x = reset();
    bool native = true;
    memory[2] = front; memory[3] = rear;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO);
    assert(!native && payload_reads == 0 && copies == 0 && writes == 0);
    cases++;
}

int main(void)
{
    struct acpm_xfer x = reset();
    acpm.intgr = &memory[8];
    acpm.rx_headroom = 2;
    channel.chan = NULL;
    channel.id = 2;
    int direct = acpm_do_xfer(&handle, &x);
    if (direct) {
        fprintf(stderr, "IPC2 direct-doorbell transfer returned %d\n", direct);
        return 1;
    }
    assert(memory[0] == 1 && memory[8] == BIT(2));
    assert(prepares == 1 && copies == 1 && writes == 2 && waits == 1);
    assert(!doorbells && !done);
    cases++;

    x = reset();
    acpm.intgr = &memory[8];
    channel.chan = NULL;
    channel.transport_dead = true;
    rejected(&x, -ESHUTDOWN);
    assert(!memory[8] && !waits);
    x = reset();
    channel.chan = NULL;
    rejected(&x, -ESHUTDOWN);

    x = reset();
    x.txcnt = 0;
    rejected(&x, -EINVAL);
    assert(reads == 0);
    x = reset(); x.rxd = NULL;
    rejected(&x, -EINVAL);
    assert(reads == 0);
    x = reset(); x.txcnt = SIZE_MAX / sizeof(u32) + 1;
    rejected(&x, -EINVAL);
    assert(reads == 0);
    x = reset(); channel.qlen = 0;
    rejected(&x, -EINVAL);
    assert(reads == 0);
    x = reset(); channel.qlen = 1;
    rejected(&x, -EINVAL);
    assert(reads == 0);
    x = reset(); channel.mlen = 17;
    rejected(&x, -EINVAL);
    assert(reads == 0);
    x = reset(); memory[0] = channel.qlen;
    rejected(&x, -EIO);
    x = reset(); memory[2] = memory[3] = channel.qlen;
    bool native = true;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO);
    assert(!native && payload_reads == 0 && copies == 0 && writes == 0);
    cases++;
    x = reset(); memory[2] = channel.qlen;
    rejected(&x, -EIO);
    x = reset(); memory[1] = channel.qlen;
    rejected(&x, -EIO);

    for (size_t tx = 0; tx <= 8; tx++)
        for (size_t rx = 0; rx <= 8; rx++) {
            x = reset(); x.txcnt = tx; x.rxcnt = rx;
            if (tx >= 1 && tx <= 4 && rx <= 4)
                accepted(&x);
            else {
                rejected(&x, -EINVAL);
                assert(reads == 0);
            }
        }
    const size_t huge[] = {5, SIZE_MAX / 4 + 1, SIZE_MAX / 4 + 2,
                           SIZE_MAX / 4 + 4, SIZE_MAX - 3, SIZE_MAX};
    for (unsigned i = 0; i < sizeof(huge) / sizeof(huge[0]); i++) {
        x = reset(); x.txcnt = huge[i]; rejected(&x, -EINVAL); assert(reads == 0);
        x = reset(); x.rxcnt = huge[i]; rejected(&x, -EINVAL); assert(reads == 0);
    }
    const unsigned lengths[] = {0, 1, 2, 3, 4, 5, 7, 8, 12, 16, 17, UINT32_MAX};
    for (unsigned i = 0; i < sizeof(lengths) / sizeof(lengths[0]); i++) {
        x = reset(); channel.mlen = lengths[i]; x.txcnt = 1; x.rxcnt = 0; x.rxd = NULL;
        if (lengths[i] && lengths[i] % 4 == 0)
            accepted(&x);
        else {
            rejected(&x, -EINVAL);
            assert(reads == 0);
        }
    }
    x = reset(); x.txd = NULL; rejected(&x, -EINVAL); assert(reads == 0);
    x = reset(); x.acpm_chan_id = 1; rejected(&x, -EINVAL); assert(reads == 0);
    x = reset(); channel.poll_completion = false; rejected(&x, -EOPNOTSUPP); assert(reads == 0);

    for (unsigned q = 2; q <= 16; q++) {
        for (unsigned front = 0; front < q; front++) {
            x = reset(); channel.qlen = q; memory[0] = front;
            unsigned next = (front + 1) % q;
            memory[1] = memory[2] = (next + 1) % q;
            accepted(&x);
            x = reset(); channel.qlen = q; memory[2] = memory[3] = front;
            native = true;
            assert(acpm_get_rx(&channel, &x, &native) == 0);
            assert(!native && copies == 0 && writes == 0);
            cases++;
        }
        const unsigned invalid[] = {q, q + 1, UINT32_MAX};
        for (unsigned j = 0; j < 3; j++) {
            for (unsigned pos = 0; pos < 3; pos++) {
                x = reset(); channel.qlen = q; memory[pos] = invalid[j];
                rejected(&x, -EIO);
            }
        }
    }
    const unsigned invalid[] = {4, 5, UINT32_MAX};
    for (unsigned i = 0; i < 3; i++) {
        invalid_rx(invalid[i], 0);
        invalid_rx(0, invalid[i]);
        for (unsigned j = 0; j < 3; j++)
            invalid_rx(invalid[i], invalid[j]);
    }
    for (unsigned pos = 1; pos <= 2; pos++) {
        x = reset(); memory[pos] = 1;
        rejected(&x, -ETIMEDOUT);
        x = reset(); script_addr = &memory[pos];
        script_values[0] = script_values[1] = 1; script_values[2] = 4;
        script_len = 3;
        rejected(&x, -EIO);
        assert(script_pos == 3);
        x = reset(); script_addr = &memory[pos];
        script_values[0] = script_values[1] = 1; script_values[2] = 2;
        script_len = 3;
        accepted(&x);
        assert(script_pos == 3);
    }

    /* Own payload, another request's cached payload, wrap, and ACK-only. */
    x = reset(); channel.qlen = 2; memory[2] = 1;
    memory[128] = 1U << 16; memory[129] = 0x1234;
    channel.rx_data[0].rxcnt = 4;
    native = false;
    assert(acpm_get_rx(&channel, &x, &native) == 0 && native);
    assert(copies == 1 && writes == 1 && reply[1] == 0x1234);
    cases++;
    for (unsigned q = 3; q <= 16; q++) {
        x = reset(); channel.qlen = q;
        memory[2] = 1; memory[3] = q - 1;
        u32 *last = &memory[128 + (q - 1) * 4];
        last[0] = 2U << 16; last[1] = 0x2211; last[2] = 0x4433; last[3] = 0x6655;
        memory[128] = 1U << 16; memory[129] = 0x1122;
        memory[130] = 0x3344; memory[131] = 0x5566;
        channel.rx_data[0].rxcnt = channel.rx_data[1].rxcnt = 4;
        native = false;
        assert(acpm_get_rx(&channel, &x, &native) == 0 && native);
        assert(copies == 2 && writes == 1 && memory[3] == 1);
        assert(!memcmp(reply, &memory[128], 16) && !memcmp(saved[1], last, 16));
        assert(channel.rx_data[0].completed && channel.rx_data[1].completed);
        cases++;
    }
    x = reset(); memory[2] = 1; memory[128] = 1U << 16;
    native = false;
    assert(acpm_get_rx(&channel, &x, &native) == 0 && native);
    assert(copies == 0 && writes == 1 && channel.rx_data[0].completed);
    cases++;
    x = reset(); memory[2] = 1;
    native = true;
    assert(acpm_get_rx(&channel, &x, &native) == -EIO && !native);
    assert(copies == 0 && writes == 0);
    cases++;

    /* Post-acceptance errors do not undo the published TX request. */
    x = reset(); wait_error = -EIO;
    assert(acpm_do_xfer(&handle, &x) == -EIO);
    assert(prepares == 1 && doorbells == 1 && writes == 1 && copies == 1 && waits == 1);
    cases++;
    x = reset(); send_error = -ENOSPC;
    assert(acpm_do_xfer(&handle, &x) == -ENOSPC);
    assert(prepares == 1 && doorbells == 1 && writes == 1 && copies == 1 && waits == 0);
    cases++;
    printf("ACPM actual-C transfer bounds: %u passed (UBSan)\n", cases);
    return 0;
}
