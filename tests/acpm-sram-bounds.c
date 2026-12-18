#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <limits.h>

typedef uint32_t u32;
typedef uint8_t u8;
typedef uint64_t u64;
typedef int64_t loff_t;
typedef uint64_t resource_size_t;
#define __iomem
#define U32_MAX UINT32_MAX
#define GFP_KERNEL 0
#define PLATFORM_DEVID_NONE -1
#define ACPM_SEQNUM_MAX 64
#define IORESOURCE_MEM 0x200
#define IORESOURCE_IO 0x100
#define IS_ALIGNED(x, a) (((x) & ((a) - 1)) == 0)
#define DIV_ROUND_UP_ULL(n, d) (((n) + (d) - 1) / (d))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define IS_ERR_OR_NULL(p) (!(p) || IS_ERR(p))
#define dev_err_probe(dev, err, ...) (err)
#define dev_info(...) ((void)0)
#define dev_vdbg(...) ((void)0)
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((UINT32_MAX << (l)) & (UINT32_MAX >> (31 - (h))))
#define guard(x) __attribute__((unused)) const void *fake_guard =

/* ACTUAL STRUCTS */
/* ACTUAL MESSAGE */
/* ACTUAL POLICY */
/* ACTUAL RX LIMITS */
struct device_node { int unused; };
struct device { struct device_node *of_node; };
struct platform_device { struct device dev; void *data; };
struct resource { resource_size_t start, end; unsigned long flags; };
/* ACTUAL MATCH DATA */
/* ACTUAL LEGACY PROFILE */
struct mbox_client { struct device *dev; bool knows_txdone; };
struct mbox_chan { unsigned id; };
struct acpm_queue { void *base, *front, *rear; };
struct acpm_rx_data { u32 *cmd; size_t cmdcnt; };
struct acpm_info;
struct acpm_chan {
    struct acpm_info *acpm;
    struct acpm_queue tx, rx;
    struct mbox_client cl;
    struct mbox_chan *chan;
    struct acpm_rx_data rx_data[64];
    unsigned mlen, qlen, id;
    bool poll_completion, admitted, transport_dead;
    unsigned tx_slots;
    struct exynos_mbox_msg mbox_msg;
    int rx_lock, tx_lock;
};
struct acpm_info {
    struct acpm_shmem *shmem;
    void *sram_base;
    size_t sram_size;
    struct acpm_chan *chans;
    struct device *dev;
    struct { const void *ops; } handle;
    u32 num_chans;
    u8 rx_headroom;
    const struct acpm_channel_policy *channel_policy;
    const struct acpm_rx_limits *rx_limits;
    int rx_atomic_lock, rx_error;
    void *intgr;
};
static const int exynos_acpm_driver_ops;
static u32 memory[0x20000 / 4];
static struct resource resource, mailbox_resource;
static struct acpm_match_data match;
static struct device_node node;
static struct platform_device target, clock_device;
static struct mbox_chan mailboxes[32];
static unsigned maps, reads, allocs, command_allocs, requests, releases, clocks, populations, cases;
static unsigned fail_alloc, fail_request, fail_action, actions_added;
static bool no_match, no_node, no_map, fail_clock, fail_populate;
static unsigned command_alive, bad_release_order;
static void *mutate_addr;
static unsigned mutate_seen;
static u32 mutate_value;
struct action { void (*fn)(void *); void *data; bool command; };
static struct action actions[1024];
static unsigned action_count;

static resource_size_t resource_size(const struct resource *r) { return r->end - r->start + 1; }
static unsigned long resource_type(const struct resource *r) { return r->flags & 0x1f00; }
static void *of_device_get_match_data(struct device *d) { return no_match ? NULL : &match; }
static bool has_mboxes = true;
static struct device_node *of_parse_phandle(struct device_node *n, const char *p, int i)
{
    /* The standalone discovery cases opt into Zuma's direct doorbell. */
    if (!strcmp(p, "mboxes") && !has_mboxes) return NULL;
    return no_node ? NULL : &node;
}
static int of_property_read_u32(struct device_node *n, const char *p, u32 *v)
{
    return -2;
}
static struct resource *platform_get_resource(struct platform_device *p, unsigned t, unsigned i)
{ assert(t == IORESOURCE_MEM && i == 0); return &mailbox_resource; }
static void *devm_ioremap_resource(struct device *d, struct resource *r)
{ maps++; return no_map ? (void *)-12 : memory; }
static int of_address_to_resource(struct device_node *n, int i, struct resource *r)
{ if (!n) return -EINVAL; *r = resource; return 0; }
static void of_node_put(struct device_node *n) { }

static u32 readl(const void *p)
{
    uintptr_t off = (uintptr_t)p - (uintptr_t)memory;
    assert((uintptr_t)p >= (uintptr_t)memory && off % 4 == 0);
    assert(off <= sizeof(memory) - 4 && off + 4 <= resource_size(&resource));
    reads++;
    u32 v = *(const u32 *)p;
    if (p == mutate_addr && ++mutate_seen == 1)
        *(u32 *)p = mutate_value;
    return v;
}

static void *devm_ioremap(struct device *d, resource_size_t start, size_t bytes)
{ maps++; return no_map ? NULL : memory; }

static void free_memory(void *p) { free(p); }
static void *devm_kcalloc(struct device *d, size_t n, size_t size, int flags)
{
    allocs++;
    if (allocs == fail_alloc || (size && n > 8 * 1024 * 1024 / size))
        return NULL;
    void *p = calloc(n ? n : 1, size ? size : 1);
    assert(p && action_count < 1024);
    bool cmd = size == sizeof(u32);
    actions[action_count++] = (struct action){free_memory, p, cmd};
    if (cmd) { command_allocs++; command_alive++; }
    return p;
}
static void *devm_kzalloc(struct device *d, size_t bytes, int flags)
{ return devm_kcalloc(d, 1, bytes, flags); }
static int devm_add_action_or_reset(struct device *d, void (*fn)(void *), void *p)
{
    if (++actions_added == fail_action) { fn(p); return -ENOSPC; }
    assert(action_count < 1024);
    actions[action_count++] = (struct action){fn, p, false};
    return 0;
}
static void mutex_init(int *lock) { *lock = 1; }
static void raw_spin_lock_init(int *lock) { *lock = 1; }
static struct mbox_chan *mbox_request_channel(struct mbox_client *cl, int i)
{
    unsigned id = requests++;
    if (requests == fail_request) return ERR_PTR(-EBUSY);
    assert(id < 32); mailboxes[id].id = id;
    return &mailboxes[id];
}
static void mbox_free_channel(struct mbox_chan *ch)
{
    if (command_allocs && command_alive != command_allocs) bad_release_order++;
    releases++;
}
static unsigned mbox_chan_tx_slots_available(struct mbox_chan *ch) { return 20; }
static void platform_set_drvdata(struct platform_device *p, void *d) { p->data = d; }
static struct platform_device *platform_device_register_data(struct device *d, const char *name,
                                                             int id, const void *data, size_t size)
{ clocks++; return fail_clock ? ERR_PTR(-ENODEV) : &clock_device; }
static void platform_device_unregister(struct platform_device *p) { }
static int devm_of_platform_populate(struct device *d) { populations++; return fail_populate ? -EIO : 0; }

/* ACTUAL FUNCTIONS */
/* RANGE ORACLE */

static void cleanup(void)
{
    while (action_count) {
        struct action a = actions[--action_count];
        a.fn(a.data);
        if (a.command) command_alive--;
    }
    assert(command_alive == 0);
}

static struct acpm_chan_shmem *descriptor(unsigned i)
{ return (void *)((char *)memory + 0xb000 + i * sizeof(struct acpm_chan_shmem)); }

static void reset(unsigned channels)
{
    assert(action_count == 0);
    memset(memory, 0, sizeof(memory)); memset(&target, 0, sizeof(target));
    resource = (struct resource){.start = 0x15700000, .end = 0x1571ffff, .flags = IORESOURCE_MEM};
    mailbox_resource = (struct resource){.start = 0x15110000, .end = 0x15110fff, .flags = IORESOURCE_MEM};
    match = acpm_gs101;
    match.direct_doorbell = !has_mboxes;
    struct acpm_shmem *h = (void *)((char *)memory + 0xa000);
    h->num_chans = channels; h->chans = 0xb000;
    for (unsigned i = 0; i < channels && i < 8; i++) {
        struct acpm_chan_shmem *s = descriptor(i);
        s->id = i; s->mlen = 16; s->qlen = 4; s->poll_completion = 1;
        s->rx_rear = 0xc000 + i * 16; s->rx_front = s->rx_rear + 4;
        s->tx_rear = s->rx_rear + 8; s->tx_front = s->rx_rear + 12;
        s->rx_base = 0xd000 + i * 256; s->tx_base = 0xe000 + i * 256;
    }
    maps = reads = allocs = command_allocs = requests = releases = clocks = populations = 0;
    fail_alloc = fail_request = fail_action = actions_added = command_alive = bad_release_order = 0;
    no_match = no_node = no_map = fail_clock = fail_populate = false;
    mutate_addr = NULL; mutate_seen = 0; mutate_value = 0;
}

static void reject_layout(void)
{
    assert(acpm_probe(&target) == -EINVAL);
    assert(requests == 0 && clocks == 0 && populations == 0);
    cleanup(); assert(bad_release_order == 0); cases++;
}

static void range_oracle(void)
{
#ifdef HAS_RANGE_HELPER
    const size_t sizes[] = {0, 1, 3, 4, 28, sizeof(memory), UINT32_MAX, SIZE_MAX};
    const size_t values[] = {0, 1, 2, 4, 72, UINT32_MAX, SIZE_MAX};
    for (unsigned s = 0; s < 8; s++) {
        size_t size = sizes[s];
        const size_t offsets[] = {0, 1, 3, 4, size ? size - 1 : 0,
                                   size, size >= 4 ? size - 4 : 0, SIZE_MAX};
        for (unsigned o = 0; o < 8; o++)
            for (unsigned c = 0; c < 7; c++)
                for (unsigned n = 0; n < 7; n++) {
                    __uint128_t end = (__uint128_t)offsets[o] +
                                      (__uint128_t)values[c] * values[n];
                    bool expected = offsets[o] % 4 == 0 && end <= size;
                    assert(acpm_sram_range(size, offsets[o], values[c], values[n]) == expected);
                    cases++;
                }
    }
#endif
}

static void complete(unsigned count)
{
    assert(acpm_probe(&target) == 0);
    unsigned expected_requests = has_mboxes ? count : 0;
    assert(requests == expected_requests && clocks == 1 && populations == 1);
    struct acpm_info *info = target.data;
    assert(info->intgr == (has_mboxes ? NULL : (char *)memory + 0x40));
    assert(info->num_chans == count && info->sram_size == resource_size(&resource));
    assert(info->rx_headroom == match.rx_headroom);
    for (unsigned i = 0; i < count; i++) {
        assert(info->chans[i].acpm == info);
        assert(info->chans[i].rx_lock == 1 && info->chans[i].tx_lock == 1);
    }
    cleanup();
    assert(releases == expected_requests && bad_release_order == 0);
    cases++;
}

int main(void)
{
    has_mboxes = false;
    const unsigned bad_headroom[] = {0, 3, 255};
    for (unsigned i = 0; i < 3; i++) {
        reset(1); match.rx_headroom = bad_headroom[i];
        reject_layout(); assert(maps == 0 && reads == 0);
    }
    reset(1); match.rx_headroom = 2; descriptor(0)->qlen = 2;
    complete(1); assert(command_allocs == 0);
    reset(1); match.rx_headroom = 2; descriptor(0)->qlen = 3;
    complete(1); assert(command_allocs == 64);
    reset(1); match.rx_headroom = 1; descriptor(0)->qlen = 2;
    complete(1); assert(command_allocs == 64);
    reset(1);
    resource.end = resource.start + 0xa000 + sizeof(struct acpm_shmem) - 2;
    assert(acpm_probe(&target) == -EINVAL);
    assert(maps == 0 && reads == 0 && requests == 0);
    cleanup(); cases++;
    reset(1); descriptor(0)->qlen = 0; descriptor(0)->mlen = UINT32_MAX;
    assert(acpm_probe(&target) == 0);
    assert(command_allocs == 0 && requests == 0);
    cleanup(); assert(releases == 0); cases++;
    reset(2); descriptor(1)->tx_front = sizeof(memory);
    assert(acpm_probe(&target) == -EINVAL);
    assert(requests == 0 && clocks == 0);
    cleanup(); cases++;
    reset(1); descriptor(0)->tx_front = sizeof(memory) - 1;
    assert(acpm_probe(&target) == -EINVAL);
    assert(requests == 0 && clocks == 0);
    cleanup(); cases++;
    reset(1);
    ((struct acpm_shmem *)((char *)memory + 0xa000))->chans = sizeof(memory) - 4;
    assert(acpm_probe(&target) == -EINVAL);
    assert(allocs == 1 && requests == 0 && clocks == 0);
    cleanup(); cases++;
    range_oracle();
    for (unsigned i = 0; i <= 3; i++) { reset(i); complete(i); }

    for (unsigned delta = 0; delta < 28; delta++) {
        reset(1); resource.end = resource.start + 0xa000 + delta - 1;
        reject_layout(); assert(maps == 0 && reads == 0);
    }
    const loff_t bad_init[] = {-1, -4, INT64_MIN, INT64_MAX, 0x20000, 0x100000000LL, 0xa001};
    for (unsigned i = 0; i < sizeof(bad_init) / sizeof(bad_init[0]); i++) {
        reset(1); match.initdata_base = bad_init[i];
        reject_layout(); assert(maps == 0 && reads == 0);
    }
    for (unsigned mode = 0; mode < 5; mode++) {
        reset(1);
        if (mode == 0) resource.flags = IORESOURCE_IO;
        if (mode == 1) resource.start++, resource.end++;
        if (mode == 2) resource.end = resource.start + (u64)UINT32_MAX;
        if (mode == 3) resource.end = resource.start - 1;
        if (mode == 4) resource.flags = IORESOURCE_MEM | IORESOURCE_IO;
        reject_layout(); assert(maps == 0 && reads == 0);
    }
    reset(1); resource.end = resource.start + (u64)UINT32_MAX - 1; complete(1);
    reset(0); resource.end = resource.start + 0xa000 + sizeof(struct acpm_shmem) - 1;
    ((struct acpm_shmem *)((char *)memory + 0xa000))->chans = 0;
    complete(0);

    const u32 bad_table[] = {1, 0xb001, sizeof(memory) - 4, sizeof(memory), UINT32_MAX};
    for (unsigned i = 0; i < 5; i++) {
        reset(1); ((struct acpm_shmem *)((char *)memory + 0xa000))->chans = bad_table[i];
        reject_layout(); assert(allocs == 1 && reads == 2);
    }
    reset(1); ((struct acpm_shmem *)((char *)memory + 0xa000))->num_chans = UINT32_MAX;
    reject_layout(); assert(allocs == 1 && reads == 2);
    reset(1); ((struct acpm_shmem *)((char *)memory + 0xa000))->chans = sizeof(memory) - sizeof(struct acpm_chan_shmem);
    * (struct acpm_chan_shmem *)((char *)memory + sizeof(memory) - sizeof(struct acpm_chan_shmem)) = *descriptor(0);
    complete(1);

    const size_t fields[] = {offsetof(struct acpm_chan_shmem, rx_base), offsetof(struct acpm_chan_shmem, tx_base),
        offsetof(struct acpm_chan_shmem, rx_rear), offsetof(struct acpm_chan_shmem, rx_front),
        offsetof(struct acpm_chan_shmem, tx_rear), offsetof(struct acpm_chan_shmem, tx_front)};
    const u32 bad_offsets[] = {1, sizeof(memory) - 1, sizeof(memory), sizeof(memory) + 4, UINT32_MAX};
    for (unsigned f = 0; f < 6; f++)
        for (unsigned v = 0; v < 5; v++) {
            reset(1); *(u32 *)((char *)descriptor(0) + fields[f]) = bad_offsets[v];
            reject_layout(); assert(command_allocs == 0);
        }
    const u32 geometry[][2] = {{UINT32_MAX, UINT32_MAX}, {0x40000001, 16}, {4, 0x40000000}};
    for (unsigned i = 0; i < 3; i++) {
        reset(1); descriptor(0)->qlen = geometry[i][0]; descriptor(0)->mlen = geometry[i][1];
        reject_layout(); assert(command_allocs == 0);
    }
    reset(1); descriptor(0)->rx_base = sizeof(memory) - 64; descriptor(0)->tx_base = sizeof(memory) - 64;
    complete(1);
    reset(1); descriptor(0)->tx_front = sizeof(memory) - 4; complete(1);
    reset(0); ((struct acpm_shmem *)((char *)memory + 0xa000))->chans = sizeof(memory); complete(0);
    reset(1); descriptor(0)->qlen = 0; descriptor(0)->mlen = UINT32_MAX;
    descriptor(0)->rx_base = descriptor(0)->tx_base = sizeof(memory); complete(1); assert(command_allocs == 0);
    reset(1); descriptor(0)->mlen = 0; descriptor(0)->qlen = UINT32_MAX;
    descriptor(0)->rx_base = descriptor(0)->tx_base = sizeof(memory); complete(1); assert(command_allocs == 0);
    reset(1); descriptor(0)->qlen = 1; complete(1); assert(command_allocs == 0);
    reset(1); descriptor(0)->mlen = 15; complete(1); assert(command_allocs == 0);

    for (unsigned failure = 1; failure <= 130; failure++) {
        reset(2); fail_alloc = failure;
        assert(acpm_probe(&target) == -ENOMEM && requests == 0 && clocks == 0);
        cleanup(); assert(releases == 0); cases++;
    }
    for (unsigned failure = 1; failure <= 2; failure++) {
        has_mboxes = true;
        reset(2); fail_request = failure;
        assert(acpm_probe(&target) == -EBUSY && requests == failure && clocks == 0);
        cleanup(); assert(releases == failure - 1 && bad_release_order == 0); cases++;
        reset(2); fail_action = failure;
        assert(acpm_probe(&target) == -ENOSPC);
        cleanup(); assert(releases == (failure == 1 ? 0 : 2) && bad_release_order == 0); cases++;
        has_mboxes = false;
    }
    reset(1); no_match = true; reject_layout(); assert(maps == 0 && reads == 0);
    reset(1); no_node = true; reject_layout(); assert(maps == 0 && reads == 0);
    reset(1); no_map = true; assert(acpm_probe(&target) == -ENOMEM && reads == 0); cleanup(); cases++;
    reset(1); mailbox_resource.end = mailbox_resource.start + 0x3f;
    reject_layout(); assert(maps == 1 && reads == 0);
    has_mboxes = true;
    reset(2); fail_clock = true; assert(acpm_probe(&target) == -ENODEV); cleanup(); assert(releases == 2 && bad_release_order == 0); cases++;
    reset(2); fail_populate = true; assert(acpm_probe(&target) == -EIO); cleanup(); assert(releases == 2 && bad_release_order == 0); cases++;
    has_mboxes = false;

    const size_t captured[] = {offsetof(struct acpm_chan_shmem, qlen), offsetof(struct acpm_chan_shmem, mlen),
        offsetof(struct acpm_chan_shmem, id), offsetof(struct acpm_chan_shmem, poll_completion),
        offsetof(struct acpm_chan_shmem, rx_base), offsetof(struct acpm_chan_shmem, tx_base),
        offsetof(struct acpm_chan_shmem, rx_rear), offsetof(struct acpm_chan_shmem, rx_front),
        offsetof(struct acpm_chan_shmem, tx_rear), offsetof(struct acpm_chan_shmem, tx_front)};
    for (unsigned f = 0; f < 10; f++) {
        reset(1); mutate_addr = (char *)descriptor(0) + captured[f]; mutate_value = UINT32_MAX;
        assert(acpm_probe(&target) == 0 && mutate_seen == 1);
        struct acpm_info *info = target.data;
        assert(info->chans[0].qlen == 4 && info->chans[0].mlen == 16);
        assert(info->chans[0].tx.base == (char *)memory + 0xd000);
        assert(info->chans[0].rx.base == (char *)memory + 0xe000);
        assert(info->chans[0].tx.rear == (char *)memory + 0xc000);
        assert(info->chans[0].tx.front == (char *)memory + 0xc004);
        assert(info->chans[0].rx.rear == (char *)memory + 0xc008);
        assert(info->chans[0].rx.front == (char *)memory + 0xc00c);
        cleanup(); assert(bad_release_order == 0); cases++;
    }
    reset(2); mutate_addr = &((struct acpm_shmem *)((char *)memory + 0xa000))->chans; mutate_value = UINT32_MAX; complete(2); assert(mutate_seen == 1);
    reset(2); mutate_addr = &((struct acpm_shmem *)((char *)memory + 0xa000))->num_chans; mutate_value = UINT32_MAX; complete(2); assert(mutate_seen == 1);
    /* Aliasing is permitted by this spatial predicate, not certified as ownership. */
    reset(1); descriptor(0)->rx_base = 0xa000; descriptor(0)->tx_base = 0xa000;
    descriptor(0)->tx_front = descriptor(0)->rx_rear; complete(1);
    printf("ACPM actual-C SRAM discovery: %u passed (UBSan)\n", cases);
    return 0;
}
