#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>

typedef uint32_t u32;
typedef uint8_t u8;
typedef pthread_mutex_t spinlock_t;
typedef pthread_mutex_t raw_spinlock_t;
#define spin_lock_irqsave(l, flags) do { (flags) = 0; assert(!pthread_mutex_lock(l)); } while (0)
#define spin_unlock_irqrestore(l, flags) do { (void)(flags); assert(!pthread_mutex_unlock(l)); } while (0)
#define raw_spin_lock_irqsave spin_lock_irqsave
#define raw_spin_unlock_irqrestore spin_unlock_irqrestore
static void disable_irq_nosync(int irq) { abort(); }
static void irq_wake_thread(int irq, void *data) { abort(); }
#define __iomem
#define __counted_by_ptr(n)
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((UINT32_MAX >> (31 - (h))) & (UINT32_MAX << (l)))
#define ACPM_SEQNUM_MAX 64
#define ACPM_TX_TIMEOUT_US 500000
#define DECLARE_BITMAP(n, bits) uint64_t n
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define IS_ERR_OR_NULL(p) (!(p) || IS_ERR(p))
#define unlikely(x) (x)
#define dev_err(dev, ...) ((void)(dev))
#define EXYNOS_MBOX_CHAN_TYPE_DOORBELL 0
/* ACTUAL CORE CONSTANTS */
#define HRTIMER_MODE_REL 0
struct mutex { pthread_mutex_t native; };

static pthread_mutex_t coordination = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t condition = PTHREAD_COND_INITIALIZER;
static pthread_mutex_t *observed_lock;
static bool observe_writer, writer_waiting, pause_provider, provider_waiting, release_provider;
static unsigned timer_starts, module_refs;

static pthread_mutex_t *lock_guard(void *raw)
{
    pthread_mutex_t *p = raw;
    if (p == observed_lock) {
        pthread_mutex_lock(&coordination);
        if (observe_writer) { writer_waiting = true; pthread_cond_broadcast(&condition); }
        pthread_mutex_unlock(&coordination);
    }
    assert(!pthread_mutex_lock(p));
    return p;
}
static void unlock_guard(pthread_mutex_t **p)
{ if (*p) { assert(!pthread_mutex_unlock(*p)); *p = NULL; } }
#define JOIN_(a, b) a##b
#define JOIN(a, b) JOIN_(a, b)
#define guard(kind) pthread_mutex_t * __attribute__((cleanup(unlock_guard))) JOIN(held_, __COUNTER__) = lock_guard
#define scoped_guard(kind, p) for (pthread_mutex_t * __attribute__((cleanup(unlock_guard))) held = lock_guard(p); held; unlock_guard(&held))

struct driver { int owner; };
struct device { struct driver *driver; void *data; };
struct mbox_client {
    struct device *dev;
    bool tx_block, knows_txdone;
    unsigned tx_tout;
    void (*tx_prepare)(struct mbox_client *, void *);
    void (*tx_done)(struct mbox_client *, void *, int);
};
struct mbox_controller;
struct mbox_chan {
    struct mbox_controller *mbox;
    struct mbox_client *cl;
    pthread_mutex_t lock;
    int tx_complete, tx_status;
    void *active_req;
    unsigned txdone_method, msg_count, msg_free;
    void *msg_data[MBOX_TX_QUEUE_LEN];
};
struct mbox_chan_ops {
    int (*send_data)(struct mbox_chan *, void *);
    int (*startup)(struct mbox_chan *);
    void (*shutdown)(struct mbox_chan *);
};
struct mbox_controller {
    struct device *dev;
    const struct mbox_chan_ops *ops;
    int num_chans;
    struct mbox_chan *chans;
    pthread_mutex_t poll_hrt_lock;
    int poll_hrt;
};
/* ACTUAL MESSAGE */
struct acpm_info;
struct acpm_shmem;
struct acpm_channel_policy;
struct acpm_handle { struct acpm_info *info; };
/* ACTUAL ACPM STRUCTS */
struct acpm_xfer { unsigned acpm_chan_id; size_t txcnt, rxcnt; const u32 *txd; u32 *rxd; };
#define handle_to_acpm_info(h) ((h)->info)

static struct driver driver;
static struct device device = { .driver = &driver };
static struct mbox_chan mailbox;
static struct mbox_controller controller;
static struct acpm_info acpm;
static struct acpm_chan channel;
static pthread_mutex_t con_mutex = PTHREAD_MUTEX_INITIALIZER;
static u32 sram[128], registers[64], command[4];
static unsigned reads, writes, rings, prepares, waits, provider_calls, cases;
/* Contract faults: missing/invalid status, successor, busy, full API queue. */
static unsigned inject;
static struct exynos_mbox_msg foreign;
static void *last_message;

static void *dev_get_drvdata(struct device *d) { return d->data; }
static void init_completion(int *p) { *p = 0; }
static void complete(int *p) { (*p)++; }
static unsigned long msecs_to_jiffies(unsigned long n) { return n; }
static int wait_for_completion_timeout(int *p, unsigned long n) { abort(); }
static void hrtimer_start(int *timer, int delay, int mode) { timer_starts++; }
static bool try_module_get(int owner) { module_refs++; return true; }
static void module_put(int owner) { assert(module_refs); module_refs--; }

static u32 readl(const void *p)
{
    uintptr_t a = (uintptr_t)p;
    assert((a >= (uintptr_t)sram && a + 4 <= (uintptr_t)(sram + 128)) ||
           (a >= (uintptr_t)registers && a + 4 <= (uintptr_t)(registers + 64)));
    reads++;
    return *(const u32 *)p;
}
static void writel(u32 v, void *p)
{
    if ((uintptr_t)p >= (uintptr_t)registers && (uintptr_t)p < (uintptr_t)(registers + 64))
        rings++;
    writes++;
    *(u32 *)p = v;
}
static void __iowrite32_copy(void *p, const u32 *v, size_t n)
{
    assert((uintptr_t)p >= (uintptr_t)sram && (uintptr_t)p + n * 4 <= (uintptr_t)(sram + 128));
    memcpy(p, v, n * 4);
}
#define readl_poll_timeout(addr, value, condition, delay, timeout) ({ \
    value = readl(addr); (condition) ? 0 : -ETIMEDOUT; })

/* ACTUAL PROVIDER */
static struct exynos_mbox_driver_data match;
static struct exynos_mbox exynos;
static int provider_send(struct mbox_chan *ch, void *p)
{
    provider_calls++; last_message = p;
    pthread_mutex_lock(&coordination);
    if (pause_provider) {
        provider_waiting = true; pthread_cond_broadcast(&condition);
        while (!release_provider) pthread_cond_wait(&condition, &coordination);
    }
    pthread_mutex_unlock(&coordination);
    if (inject == 4) return -EBUSY;
    int ret = exynos_mbox_send_data(ch, p);
#ifdef HAS_RESULT
    if (inject == 1) ((struct exynos_mbox_msg *)p)->result = -EINPROGRESS;
    if (inject == 2) ((struct exynos_mbox_msg *)p)->result = 1;
    if (inject == 6) ((struct exynos_mbox_msg *)p)->result = -ENOMEM;
#endif
    if (inject == 3) {
        /* Deliberate contract violation under the already held core lock. */
        ch->msg_data[ch->msg_free] = &foreign;
        ch->msg_free = (ch->msg_free + 1) % MBOX_TX_QUEUE_LEN;
        ch->msg_count++;
    }
    return ret;
}
static const struct mbox_chan_ops ops = { .send_data = provider_send };
/* ACTUAL CORE */

/* OF lookup is modeled; actual core bind/free and queue state are exercised. */
static struct mbox_chan *mbox_request_channel(struct mbox_client *cl, int index)
{
    int ret = mbox_bind_client(&mailbox, cl);
    return ret ? ERR_PTR(ret) : &mailbox;
}
static int acpm_prepare_xfer(struct acpm_chan *ch, const struct acpm_xfer *x)
{
    prepares++;
    if (inject == 5) {
        /* Deliberate producer violation after the ACPM preflight check. */
        mailbox.active_req = &foreign;
        for (unsigned i = 0; i < MBOX_TX_QUEUE_LEN; i++)
            assert(add_to_rbuf(&mailbox, &foreign) >= 0);
    }
    return 0;
}
static int acpm_prepare_xfer_locked(struct acpm_chan *ch, const struct acpm_xfer *x)
{ return acpm_prepare_xfer(ch, x); }

static int acpm_wait_for_message_response(struct acpm_chan *ch, const struct acpm_xfer *x)
{ waits++; return 0; }
/* ACTUAL ACPM */

static void reset(void)
{
    static bool initialized;
    if (initialized) {
        acpm_free_mbox_chans(&acpm);
        assert(!module_refs);
        pthread_mutex_destroy(&channel.tx_lock.native);
        pthread_mutex_destroy(&channel.rx_lock.native);
        pthread_mutex_destroy(&mailbox.lock);
    }
    initialized = true;
    memset(&channel, 0, sizeof(channel)); memset(&mailbox, 0, sizeof(mailbox));
    memset(sram, 0, sizeof(sram)); memset(registers, 0, sizeof(registers));
    pthread_mutex_init(&channel.tx_lock.native, NULL); pthread_mutex_init(&channel.rx_lock.native, NULL);
    pthread_mutex_init(&mailbox.lock, NULL);
    mailbox.mbox = &controller; mailbox.txdone_method = MBOX_TXDONE_BY_ACK;
    controller = (struct mbox_controller){ .dev = &device, .ops = &ops, .num_chans = 16, .chans = &mailbox };
    acpm = (struct acpm_info){ .chans = &channel, .num_chans = 1, .dev = &device, .rx_headroom = 1 };
    acpm.handle.info = &acpm; channel.acpm = &acpm;
    channel.admitted = channel.poll_completion = true; channel.qlen = 4; channel.mlen = 16;
    channel.tx.front = &sram[0]; channel.tx.rear = &sram[1]; channel.tx.base = &sram[8];
    channel.rx.front = &sram[2]; channel.rx.rear = &sram[3]; channel.rx.base = &sram[64];
    match = (struct exynos_mbox_driver_data){ .intgr = 0x40, .intmr = 0x28, .intmr_mask = BIT(0),
        .num_chans = 16, .tx_mask = BIT(0), .preserve_irq_mask = true };
    exynos = (struct exynos_mbox){ .regs = registers, .mbox = &controller, .data = &match };
    device.data = &exynos; registers[0x28 / 4] = BIT(0);
    reads = writes = rings = prepares = waits = provider_calls = timer_starts = 0;
    inject = 0; last_message = NULL; observed_lock = &channel.tx_lock.native;
    observe_writer = writer_waiting = pause_provider = provider_waiting = release_provider = false;
#ifdef HAS_RESULT
    assert(acpm_request_mbox(&channel) == 0);
#else
    channel.cl.dev = &device;
    channel.chan = mbox_request_channel(&channel.cl, 0);
    assert(!IS_ERR(channel.chan));
#endif
}
static int transfer(void)
{
    const struct acpm_xfer x = { .acpm_chan_id = 0, .txd = command, .txcnt = 4 };
    return acpm_do_xfer(&acpm.handle, &x);
}
static void retired(void)
{
    assert(!mailbox.cl && mailbox.active_req == MBOX_NO_MSG && !module_refs && !timer_starts);
#ifdef HAS_RESULT
    assert(channel.transport_dead && !channel.chan);
    unsigned before = reads, w = writes, pc = provider_calls, prep = prepares;
    assert(transfer() == -ESHUTDOWN);
    assert(reads == before && writes == w && provider_calls == pc && prepares == prep);
#endif
    cases++;
}
static void *writer(void *p) { *(int *)p = transfer(); return NULL; }

int main(void)
{
    /* Baseline RED is behavioral: queue token hides -EIO and old ACK retries it. */
    reset(); registers[0x28 / 4] = 0;
    assert(transfer() == -EIO);
    assert(!rings && !waits && prepares == 1 && sram[0] == 1);
    retired();
    registers[0x28 / 4] = BIT(0);
    assert(mbox_send_message(&mailbox, &foreign) == -EINVAL);
    assert(!rings); cases++;

    reset(); assert(transfer() == 0);
    assert(rings == 1 && waits == 1 && mailbox.active_req == MBOX_NO_MSG && !mailbox.msg_count);
#ifdef HAS_RESULT
    assert(last_message == &channel.mbox_msg && channel.mbox_msg.result == 0);
#endif
    cases++;

    for (unsigned fault = 1; fault <= 6; fault++) {
        reset(); inject = fault;
        assert(transfer() == (fault == 5 ? -ENOBUFS : -EIO));
        assert(!waits); retired();
        unsigned old = rings;
        inject = 0; registers[0x28 / 4] = BIT(0);
        assert(mbox_send_message(&mailbox, &foreign) == -EINVAL && rings == old);
        /* Real free leaves raw ring entries; real rebind resets their reachability. */
#ifdef HAS_RESULT
        assert(acpm_request_mbox(&channel) == -ESHUTDOWN);
        struct acpm_chan fresh = { .acpm = &acpm };
        pthread_mutex_init(&fresh.tx_lock.native, NULL);
        assert(acpm_request_mbox(&fresh) == 0);
        assert(fresh.cl.knows_txdone && !fresh.cl.tx_block && !fresh.cl.tx_done && !fresh.cl.tx_prepare);
        assert(!mailbox.msg_count && mailbox.active_req == MBOX_NO_MSG && mailbox.txdone_method == MBOX_TXDONE_BY_ACK);
        foreign = (struct exynos_mbox_msg){ .chan_id = 0, .result = -EINPROGRESS };
        assert(mbox_send_message(&mailbox, &foreign) >= 0 && foreign.result == 0);
        mbox_client_txdone(&mailbox, 0);
        assert(rings == old + 1 && !timer_starts);
        scoped_guard(mutex, &fresh.tx_lock) acpm_close_mbox(&fresh);
        pthread_mutex_destroy(&fresh.tx_lock.native);
        assert(channel.transport_dead); cases++;
#endif
    }

    /* Pre-existing queue: fail before SRAM access; no ACK can submit its head. */
    reset(); mailbox.active_req = &foreign;
    assert(add_to_rbuf(&mailbox, &foreign) >= 0);
    assert(transfer() == -EIO);
    assert(!reads && !writes && !prepares && !provider_calls); retired();
    reset(); mailbox.active_req = &foreign;
    assert(transfer() == -EIO);
    assert(!provider_calls && !waits && mailbox.msg_count == 1); retired();
    reset(); mailbox.active_req = &foreign;
    for (unsigned i = 0; i < MBOX_TX_QUEUE_LEN; i++) assert(add_to_rbuf(&mailbox, &foreign) >= 0);
    assert(transfer() == -EIO && !reads && !writes); retired();

    /* Actual API rejects a full queue; it does not invoke the provider. */
    reset(); mailbox.active_req = &foreign;
    for (unsigned i = 0; i < MBOX_TX_QUEUE_LEN; i++) assert(add_to_rbuf(&mailbox, &foreign) >= 0);
    assert(mbox_send_message(&mailbox, &foreign) == -ENOBUFS && !provider_calls);
    acpm_free_mbox_chans(&acpm); retired();

    /* Writer2 is demonstrably waiting for writer1's TX lock when quarantine occurs. */
    reset(); registers[0x28 / 4] = 0; pause_provider = true;
    pthread_t first, second; int first_ret = 1, second_ret = 1;
    assert(!pthread_create(&first, NULL, writer, &first_ret));
    pthread_mutex_lock(&coordination);
    while (!provider_waiting) pthread_cond_wait(&condition, &coordination);
    observe_writer = true;
    pthread_mutex_unlock(&coordination);
    assert(!pthread_create(&second, NULL, writer, &second_ret));
    pthread_mutex_lock(&coordination);
    while (!writer_waiting) pthread_cond_wait(&condition, &coordination);
    release_provider = true; pthread_cond_broadcast(&condition);
    pthread_mutex_unlock(&coordination);
    assert(!pthread_join(first, NULL) && !pthread_join(second, NULL));
    assert(first_ret == -EIO && second_ret == -ESHUTDOWN && provider_calls == 1 && prepares == 1);
    retired();

    reset(); acpm_free_mbox_chans(&acpm); retired();
    acpm_free_mbox_chans(&acpm); assert(!module_refs); cases++;
    printf("acpm-mailbox-lifetime: %u core/provider/client scenarios passed\n", cases);
    return 0;
}
