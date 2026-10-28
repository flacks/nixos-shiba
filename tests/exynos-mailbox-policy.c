#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <stdatomic.h>
#include <sched.h>
#include <pthread.h>

typedef uint32_t u32;
#define __iomem
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((UINT32_MAX << (l)) & (UINT32_MAX >> (31 - (h))))
#define HWEIGHT32(n) __builtin_popcount(n)
#define GFP_KERNEL 0
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define dev_err(dev, ...) ((void)(dev))
#define dev_err_probe(dev, err, ...) (err)
#define EXYNOS_MBOX_CHAN_TYPE_DOORBELL 0
#define IRQ_NONE 0
#define IRQ_HANDLED 1
#define IRQ_WAKE_THREAD 2
/* ACTUAL IRQ FLAGS */
#define IORESOURCE_MEM 0x200
#define IS_ALIGNED(x, n) (!((x) & ((n) - 1)))
typedef int irqreturn_t;
static bool model_rt;
static _Thread_local bool primary_context, irqs_disabled;
static _Thread_local unsigned raw_depth;
typedef struct { atomic_flag held; } spinlock_t;
typedef struct { atomic_flag held; } raw_spinlock_t;
static void spin_lock_init(spinlock_t *l) { atomic_flag_clear(&l->held); }
static void spin_lock(spinlock_t *l)
{
    assert(!model_rt || (!primary_context && !raw_depth));
    while (atomic_flag_test_and_set(&l->held)) sched_yield();
}
#define spin_lock_irqsave(l, flags) do { \
    (flags) = irqs_disabled; if (!model_rt) irqs_disabled = true; spin_lock(l); \
} while (0)
#define spin_unlock_irqrestore(l, flags) do { \
    atomic_flag_clear(&(l)->held); irqs_disabled = (flags); \
} while (0)
static void raw_spin_lock_init(raw_spinlock_t *l) { atomic_flag_clear(&l->held); }
static void raw_lock(raw_spinlock_t *l)
{
    while (atomic_flag_test_and_set(&l->held)) sched_yield();
    raw_depth++;
}
#define raw_spin_lock_irqsave(l, flags) do { \
    (flags) = irqs_disabled; irqs_disabled = true; raw_lock(l); \
} while (0)
#define raw_spin_unlock_irqrestore(l, flags) do { \
    assert(raw_depth); raw_depth--; atomic_flag_clear(&(l)->held); irqs_disabled = (flags); \
} while (0)
static spinlock_t *lock_guard(spinlock_t *l) { spin_lock(l); return l; }
static void unlock_guard(spinlock_t **l) { if (*l) { atomic_flag_clear(&(*l)->held); *l = NULL; } }
#define JOIN_(a, b) a##b
#define JOIN(a, b) JOIN_(a, b)
#define guard(kind) spinlock_t * __attribute__((cleanup(unlock_guard))) JOIN(held_, __COUNTER__) = lock_guard
#define scoped_guard(kind, p) for (spinlock_t * __attribute__((cleanup(unlock_guard))) held = lock_guard(p); held; unlock_guard(&held))
/* ACTUAL CORE CONSTANTS */

struct driver { int owner; };
struct device { void *driver_data; struct driver *driver; };
struct platform_device { struct device dev; };
struct clk { int unused; };
struct mbox_client {
    struct device *dev;
    bool knows_txdone;
    void (*rx_callback)(struct mbox_client *, void *);
};
struct mbox_controller;
struct mbox_chan {
    struct mbox_controller *mbox; struct mbox_client *cl;
    spinlock_t lock;
    unsigned msg_count, msg_free, txdone_method;
    void *active_req;
    int tx_complete;
};
struct mbox_chan_ops {
    int (*send_data)(struct mbox_chan *, void *);
    int (*startup)(struct mbox_chan *);
    void (*shutdown)(struct mbox_chan *);
};
struct of_phandle_args { int args_count; unsigned args[1]; };
struct mbox_controller {
    struct device *dev;
    struct mbox_chan *chans;
    const struct mbox_chan_ops *ops;
    struct mbox_chan *(*of_xlate)(struct mbox_controller *, const struct of_phandle_args *);
    int num_chans;
};
/* ACTUAL MESSAGE */
/* RX CLIENT RESULT PRESENT */
/* ACTUAL RX MESSAGE */
/* ACTUAL DATA */
/* POLICY PRESENT */
/* RX POLICY PRESENT */

static struct exynos_mbox_driver_data match;
static struct platform_device target;
static struct clk pclk;
static u32 registers[0x1000 / 4];
static unsigned maps, clock_gets, reads, writes, allocations, registrations, cases;
static unsigned fail_alloc, fail_map, fail_clock, fail_register;
static bool no_match, held, registered;
struct resource { unsigned long start, end; };
static struct resource mmio_resource;
static unsigned irq_requests, irq_enables, irq_disables, irq_syncs, irq_depth, module_refs;
static unsigned fail_irq, fail_irq_lookup;
static bool irq_held;
static bool fail_resource;
static bool fail_rx_action;
static irqreturn_t (*irq_top)(int, void *), (*irq_bottom)(int, void *);
static void *irq_data;
static unsigned irq_flags;
static unsigned irq_wakes;
static pthread_mutex_t irq_coord = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t irq_condition = PTHREAD_COND_INITIALIZER;
static unsigned irq_active;
static bool sync_waiting;
static u32 posted_ack;
static void (*ack_write_hook)(u32), (*ack_flush_hook)(u32);
static void (*mmio_observer)(const void *, bool);
static struct driver model_driver;
struct action { void (*fn)(void *); void *data; };
static struct action actions[8];
static unsigned action_count;
static void mbox_free_channel(struct mbox_chan *chan);
static bool try_module_get(int owner) { module_refs++; return true; }
static void module_put(int owner) { assert(module_refs); module_refs--; }
static void init_completion(int *p) { *p = 0; }
static const char *dev_name(struct device *d) { return "modeled-mailbox"; }
static struct resource *platform_get_resource(struct platform_device *p, unsigned type, unsigned n)
{ assert(type == IORESOURCE_MEM && n == 0); return fail_resource ? NULL : &mmio_resource; }
static unsigned long resource_size(struct resource *r) { return r->end - r->start + 1; }
static int platform_get_irq(struct platform_device *p, unsigned n)
{ assert(n == 0); return fail_irq_lookup ? -ENXIO : 80; }
static void enable_irq(int irq)
{ assert(!raw_depth && irq == 80 && irq_held && irq_depth); irq_depth--; irq_enables++; }
static void disable_irq_nosync(int irq)
{ assert(irq == 80 && irq_held); irq_depth++; irq_disables++; }
static void synchronize_irq(int irq)
{
    assert(!raw_depth && irq == 80 && irq_held); irq_syncs++;
    pthread_mutex_lock(&irq_coord);
    if (irq_active) { sync_waiting = true; pthread_cond_broadcast(&irq_condition); }
    while (irq_active) pthread_cond_wait(&irq_condition, &irq_coord);
    pthread_mutex_unlock(&irq_coord);
}
static void irq_wake_thread(int irq, void *data)
{ assert(!raw_depth && irq == 80 && irq_held && data == irq_data); irq_wakes++; }
static void release_irq(void *p)
{ assert(held && !registered && irq_held && irq_depth && !irq_active); irq_held = false; }
static int devm_request_threaded_irq(struct device *d, int irq,
    irqreturn_t (*top)(int, void *), irqreturn_t (*bottom)(int, void *),
    unsigned flags, const char *name, void *data)
{
    assert(irq == 80 && held && !irq_held && top && bottom);
    irq_requests++; if (fail_irq) return -EBUSY;
    assert(flags == (IRQF_ONESHOT | IRQF_NO_AUTOEN));
    irq_top = top; irq_bottom = bottom; irq_data = data; irq_flags = flags;
    irq_depth = 1; irq_held = true; actions[action_count++] = (struct action){release_irq, NULL};
    return 0;
}
static int devm_add_action_or_reset(struct device *d, void (*fn)(void *), void *data)
{
    if (fail_rx_action) { fn(data); return -ENOSPC; }
    assert(action_count < 8); actions[action_count++] = (struct action){fn, data}; return 0;
}

static void free_mem(void *p) { free(p); }
static void drop_clock(void *p) { assert(held && !registered && !irq_held); held = false; }
static void unregister(void *p)
{
    assert(held && registered);
    struct mbox_controller *m = p;
#ifdef HAS_RX_LIFECYCLE
    struct exynos_mbox *b = m->dev->driver_data;
    if (b->data->rx_mask)
        for (int i = 0; i < m->num_chans; i++) mbox_free_channel(&m->chans[i]);
#endif
    registered = false;
}
static void *device_get_match_data(struct device *d) { return no_match ? NULL : &match; }
static void *dev_get_drvdata(struct device *d) { return d->driver_data; }
static void platform_set_drvdata(struct platform_device *p, void *d) { p->dev.driver_data = d; }
static void *devm_kcalloc(struct device *d, size_t n, size_t s, int flags)
{
    if (++allocations == fail_alloc) return NULL;
    void *p = calloc(n, s);
    assert(p && action_count < 8);
    actions[action_count++] = (struct action){free_mem, p};
    return p;
}
static void *devm_kzalloc(struct device *d, size_t s, int flags)
{ return devm_kcalloc(d, 1, s, flags); }
static void *devm_platform_ioremap_resource(struct platform_device *p, unsigned i)
{ maps++; return fail_map ? ERR_PTR(-EBUSY) : registers; }
static struct clk *devm_clk_get_enabled(struct device *d, const char *name)
{
    clock_gets++; assert(strcmp(name, "pclk") == 0 && !held);
    if (fail_clock) return ERR_PTR(-EIO);
    held = true; actions[action_count++] = (struct action){drop_clock, NULL};
    return &pclk;
}
static int devm_mbox_controller_register(struct device *d, struct mbox_controller *m)
{
    registrations++; assert(held && !registered);
    if (fail_register) return -EBUSY;
    for (int i = 0; i < m->num_chans; i++) {
        m->chans[i].mbox = m; spin_lock_init(&m->chans[i].lock);
        m->chans[i].txdone_method = MBOX_TXDONE_BY_ACK;
    }
    registered = true; actions[action_count++] = (struct action){unregister, m};
    return 0;
}
static void check_reg(const void *p)
{
    uintptr_t offset = (uintptr_t)p - (uintptr_t)registers;
    assert(held && offset < sizeof(registers) && offset % 4 == 0);
}
static u32 readl(const void *p)
{
    check_reg(p); reads++;
    if (mmio_observer) mmio_observer(p, false);
#ifdef HAS_RX_LIFECYCLE
    if (match.rx_mask && p == &registers[0x2c / 4] && posted_ack) {
        u32 ack = posted_ack; posted_ack = 0;
        registers[0x2c / 4] &= ~ack;
        if (ack_flush_hook) ack_flush_hook(ack);
    }
    if (match.rx_mask && p == &registers[0x30 / 4])
        return registers[0x2c / 4] & ~registers[0x28 / 4];
#endif
    return *(const u32 *)p;
}
static void writel(u32 v, void *p)
{
    if (mmio_observer) mmio_observer(p, true);
    check_reg(p); writes++; *(u32 *)p = v;
#ifdef HAS_RX_LIFECYCLE
    if (match.rx_mask) assert(p == &registers[0x24 / 4] || p == &registers[0x40 / 4]);
    if (match.rx_mask && p == &registers[0x24 / 4]) {
        if (ack_write_hook) ack_write_hook(v);
        posted_ack |= v;
    }
#endif
}

/* ACTUAL CORE */
/* ACTUAL HELPERS */
/* ACTUAL exynos_mbox_send_data */
/* ACTUAL OPS */
/* ACTUAL RX OPS */
/* ACTUAL exynos_mbox_of_xlate */
/* ACTUAL exynos_mbox_probe */

static void sent(struct mbox_chan *chan, struct exynos_mbox_msg *msg, int expected)
{
    msg->result = -EINPROGRESS;
    assert(chan->mbox->ops->send_data(chan, msg) == 0);
    assert(msg->result == expected);
}

static void reset(bool preserve, u32 mask)
{
    assert(!raw_depth && !primary_context && !irqs_disabled);
    mmio_observer = NULL;
    assert(!action_count && !held && !registered);
    memset(&target, 0, sizeof(target)); memset(registers, 0, sizeof(registers));
    target.dev.driver = &model_driver;
    mmio_resource = (struct resource){.start = 0x15110000, .end = 0x15110fff};
    fail_resource = false;
    fail_rx_action = false;
    assert(!irq_held && !irq_active && !module_refs);
    irq_requests = irq_enables = irq_disables = irq_syncs = irq_depth = 0;
    irq_wakes = 0;
    fail_irq = fail_irq_lookup = 0; irq_top = irq_bottom = NULL; irq_data = NULL;
    sync_waiting = false; posted_ack = 0; ack_write_hook = ack_flush_hook = NULL;
    match = exynos_gs101_mbox_data;
#ifdef HAS_POLLING_POLICY
    match.tx_mask = mask; match.preserve_irq_mask = preserve;
#endif
    maps = clock_gets = reads = writes = allocations = registrations = 0;
    fail_alloc = fail_map = fail_clock = fail_register = 0;
    no_match = false;
}
static void cleanup(void)
{
    while (action_count) { struct action a = actions[--action_count]; a.fn(a.data); }
    assert(!held && !registered);
}

static void preserved_probe(void)
{
    assert(exynos850_mbox_data.intmr == 0x24);
    reset(true, BIT(2)); registers[0x28 / 4] = 0x4797;
    assert(exynos_mbox_probe(&target) == 0);
    assert(writes == 0 && reads == 1 && held && registered);
    assert(registers[0x28 / 4] == 0x4797);
    cleanup(); assert(writes == 0);
    cases++;
}

static void admitted_doorbells(void)
{
    for (unsigned id = 0; id < 18; id++) {
        reset(true, BIT(2)); registers[0x28 / 4] = 0x4797;
        assert(exynos_mbox_probe(&target) == 0);
        struct exynos_mbox *b = target.dev.driver_data;
        struct exynos_mbox_msg msg = {.chan_id = id, .chan_type = 0};
        int expected = id >= 16 ? -EINVAL : id == 2 ? 0 : -EOPNOTSUPP;
        sent(&b->mbox->chans[0], &msg, expected);
        assert(writes == (id == 2));
        if (id != 2) assert(reads == 1);
        assert(registers[0x28 / 4] == 0x4797);
        if (id == 2) assert(registers[0x40 / 4] == BIT(2));
        cleanup(); cases++;
    }
    reset(true, BIT(2)); registers[0x28 / 4] = 0x4797;
    assert(exynos_mbox_probe(&target) == 0);
    struct exynos_mbox *b = target.dev.driver_data;
    struct exynos_mbox_msg msg = {.chan_id = 2, .chan_type = 0};
    registers[0x28 / 4] &= ~BIT(2);
    sent(&b->mbox->chans[0], &msg, -EIO);
    assert(reads == 2 && writes == 0);
    cleanup(); cases++;
}

static void match_validation(void)
{
#ifdef HAS_POLLING_POLICY
    for (unsigned mode = 0; mode < 10; mode++) {
        reset(true, BIT(2)); registers[0x28 / 4] = 0x4797;
        if (mode == 0) match.num_chans = 0;
        if (mode == 1) match.num_chans = -1;
        if (mode == 2) match.num_chans = 33;
        if (mode == 3) match.intgr_shift = 17;
        if (mode == 4) match.intgr_shift = 32;
        if (mode == 5) match.intgr_shift = UINT32_MAX;
        if (mode == 6) match.tx_mask = 0;
        if (mode == 7) match.tx_mask = BIT(16);
        if (mode == 8) match.tx_mask = UINT32_MAX;
        if (mode == 9) match.intmr_mask &= ~BIT(2);
        assert(exynos_mbox_probe(&target) == -EINVAL);
        assert(!allocations && !maps && !clock_gets && !reads && !writes && !registrations);
        cleanup(); cases++;
    }
#endif
}

static void mask_matrices(void)
{
    for (unsigned mode = 0; mode < 2; mode++)
        for (unsigned bits = 0; bits <= 0xffff; bits++) {
            unsigned admitted = mode ? bits : BIT(2);
            u32 resident = 0xa5a50000U | (mode ? 0x4797 : bits);
            reset(true, admitted); registers[0x28 / 4] = resident;
            int expected = !admitted ? -EINVAL : (admitted & ~resident) ? -EIO : 0;
            assert(exynos_mbox_probe(&target) == expected);
            assert(writes == 0 && registers[0x28 / 4] == resident);
            if (!expected) {
                struct exynos_mbox *b = target.dev.driver_data;
                unsigned id = __builtin_ctz(admitted);
                struct exynos_mbox_msg msg = {.chan_id = id, .chan_type = 0};
                sent(&b->mbox->chans[15], &msg, 0);
                assert(writes == 1 && registers[0x40 / 4] == BIT(id));
                assert(registers[0x28 / 4] == resident);
            }
            unsigned old_writes = writes;
            cleanup(); assert(writes == old_writes); cases++;
        }
    for (unsigned count = 1; count <= 32; count++)
        for (unsigned shift = 0; shift <= 32; shift++) {
            reset(true, BIT(count - 1));
#ifdef HAS_POLLING_POLICY
            match.num_chans = count; match.intgr_shift = shift;
            match.intmr_mask = UINT32_MAX;
#endif
            registers[0x28 / 4] = UINT32_MAX;
            if (count + shift > 32) {
                assert(exynos_mbox_probe(&target) == -EINVAL);
                assert(!maps && !clock_gets && !reads && !writes);
            } else {
                assert(exynos_mbox_probe(&target) == 0);
                struct exynos_mbox *b = target.dev.driver_data;
                struct exynos_mbox_msg msg = {.chan_id = count - 1, .chan_type = 0};
                sent(&b->mbox->chans[0], &msg, 0);
                assert(registers[0x40 / 4] == (u32)(UINT64_C(1) << (count - 1 + shift)));
            }
            cleanup(); cases++;
        }
}

static void legacy_and_xlate(void)
{
    for (unsigned profile = 0; profile < 2; profile++) {
        reset(false, 0xffff);
        match = profile ? exynos850_mbox_data : exynos_gs101_mbox_data;
        registers[match.intmr / 4] = 0xdead0000;
        assert(exynos_mbox_probe(&target) == 0);
        assert(writes == 1 && reads == 0 && registers[match.intmr / 4] == 0xffff);
        struct exynos_mbox *b = target.dev.driver_data;
        for (unsigned id = 0; id < 16; id++) {
            struct exynos_mbox_msg msg = {.chan_id = id, .chan_type = 0};
            sent(&b->mbox->chans[0], &msg, 0);
            assert(registers[match.intgr / 4] == (u32)(UINT64_C(1) << (id + (profile ? 16 : 0))));
            cases++;
        }
        assert(reads == 0 && writes == 17);
        const unsigned invalid_ids[] = {16, 32, UINT32_MAX};
        for (unsigned i = 0; i < 3; i++) {
            struct exynos_mbox_msg msg = {.chan_id = invalid_ids[i], .chan_type = 0};
            sent(&b->mbox->chans[0], &msg, -EINVAL);
            cases++;
        }
        struct exynos_mbox_msg msg = {.chan_id = 2, .chan_type = 1};
        sent(&b->mbox->chans[0], &msg, -EINVAL);
        assert(reads == 0 && writes == 17); cases++;
        struct of_phandle_args args = {.args_count = 0};
        struct mbox_client client;
        for (int i = 0; i < 16; i++) {
            struct mbox_chan *chan = b->mbox->of_xlate(b->mbox, &args);
            assert(chan == &b->mbox->chans[i]); chan->cl = &client; cases++;
        }
        assert(PTR_ERR(b->mbox->of_xlate(b->mbox, &args)) == -EINVAL); cases++;
        b->mbox->chans[7].cl = NULL;
        assert(b->mbox->of_xlate(b->mbox, &args) == &b->mbox->chans[7]); cases++;
        args.args_count = 1;
        assert(PTR_ERR(b->mbox->of_xlate(b->mbox, &args)) == -EINVAL); cases++;
        unsigned old_writes = writes;
        cleanup(); assert(writes == old_writes);
    }
}

static void probe_failures(void)
{
    for (unsigned failure = 0; failure < 7; failure++) {
        reset(true, BIT(2)); registers[0x28 / 4] = 0x4797;
        if (failure == 0) no_match = true;
        if (failure >= 1 && failure <= 3) fail_alloc = failure;
        if (failure == 4) fail_map = 1;
        if (failure == 5) fail_clock = 1;
        if (failure == 6) fail_register = 1;
        int expected = failure == 0 ? -ENODEV : failure <= 3 ? -ENOMEM :
                       failure == 5 ? -EIO : -EBUSY;
        assert(exynos_mbox_probe(&target) == expected);
        assert(!writes && registers[0x28 / 4] == 0x4797 && !registered);
        if (failure <= 4) assert(!held && !reads);
        cleanup(); cases++;
    }
    reset(true, BIT(2)); /* Missing masked polling bit: fail after real clock enable. */
    assert(exynos_mbox_probe(&target) == -EIO);
    assert(held && clock_gets == 1 && reads == 1 && !writes && !registrations);
    cleanup(); cases++;
    reset(true, BIT(1) | BIT(2)); registers[0x28 / 4] = BIT(1) | BIT(2);
    assert(exynos_mbox_probe(&target) == 0);
    struct exynos_mbox *b = target.dev.driver_data;
    registers[0x28 / 4] &= ~BIT(1);
    struct exynos_mbox_msg msg = {.chan_id = 2, .chan_type = 0};
    sent(&b->mbox->chans[0], &msg, -EIO);
    assert(reads == 2 && writes == 0); /* All admitted bits are checked. */
    cleanup(); cases++;
}

int main(void)
{
    preserved_probe();
    admitted_doorbells();
    match_validation();
    mask_matrices();
    legacy_and_xlate();
    probe_failures();
    printf("Exynos mailbox polling policy: %u passed\n", cases);
    return 0;
}
