#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef unsigned long long u64;
typedef uint64_t resource_size_t;
#define __init
#define __iomem
#define GFP_KERNEL 0
#define IORESOURCE_MEM 0x200
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define IS_ALIGNED(v, a) (((v) & ((a) - 1)) == 0)
#define late_initcall(fn)
#define MEM_SIZE 0x58000U
#define INIT_OFF 0xa000U
#define TABLE_OFF 0xb000U
struct device_node { int unused; };
struct resource { resource_size_t start, end; unsigned long flags; };
static struct device_node node;
static struct resource resource;
static u32 memory[MEM_SIZE / 4], allowed[MEM_SIZE / 4], accesses[MEM_SIZE / 4];
static unsigned reads, refs, maps, unmaps, claims, releases, allocations, frees, sleeps, cases;
static bool held, mapped, logged;
static void *allocated;
static char logs[32768];
static size_t loglen;
static int fault;
static void *mutate_addr;
static unsigned mutate_seen;
static u32 mutate_value;

static bool of_machine_is_compatible(const char *s)
{ assert(!strcmp(s, "google,ZUMA SHIBA")); return fault != 1; }
static struct device_node *of_find_node_by_path(const char *s)
{ assert(!strcmp(s, "/acpm_ipc")); if (fault == 2) return NULL; refs++; return &node; }
static bool of_device_is_available(struct device_node *n)
{ assert(n == &node); return fault != 3; }
static bool of_device_is_compatible(struct device_node *n, const char *s)
{ assert(n == &node && !strcmp(s, "google,gs-acpm-ipc")); return fault != 4; }
static int of_property_read_u32(struct device_node *n, const char *s, u32 *v)
{ assert(n == &node && !strcmp(s, "initdata-base")); if (fault == 5) return -ENOENT; *v = fault == 6 ? 0xa004 : INIT_OFF; return 0; }
static int of_address_to_resource(struct device_node *n, int index, struct resource *r)
{
    assert(n == &node && index == 1);
    if (fault == 7) return -EIO;
    *r = resource;
    if (fault == 8) { r->start += 4; r->end += 4; }
    if (fault == 9) r->end--;
    if (fault == 10) r->flags = 0x100;
    return 0;
}
static unsigned long resource_type(const struct resource *r) { return r->flags & 0x1f00; }
static resource_size_t resource_size(const struct resource *r) { return r->end - r->start + 1; }
static void of_node_put(struct device_node *n) { if (n) { assert(n == &node && refs); refs--; } }
static void *kcalloc(size_t count, size_t size, int flags)
{
    assert(!allocated && count == 2 && size < 2048);
    allocations++;
    if (fault == 11) return NULL;
    allocated = calloc(count, size); assert(allocated); return allocated;
}
static void kfree(void *p)
{ assert(p == allocated && !held && !mapped); free(p); allocated = NULL; frees++; }
static struct resource *request_mem_region(resource_size_t start, resource_size_t size, const char *name)
{
    assert(start == 0x15700000 && size == MEM_SIZE && !strcmp(name, "shiba-acpm-snapshot"));
    assert(!held); claims++; if (fault == 12) return NULL; held = true; return &resource;
}
static void *ioremap(resource_size_t start, resource_size_t size)
{ assert(held && !mapped && start == 0x15700000 && size == MEM_SIZE); maps++; if (fault == 13) return NULL; mapped = true; return memory; }
static void iounmap(void *p) { assert(p == memory && mapped); mapped = false; unmaps++; }
static void release_mem_region(resource_size_t start, resource_size_t size)
{ assert(held && !mapped && start == 0x15700000 && size == MEM_SIZE); held = false; releases++; }
static u32 readl(const void *p)
{
    uintptr_t offset = (uintptr_t)p - (uintptr_t)memory;
    assert((uintptr_t)p >= (uintptr_t)memory && offset % 4 == 0 && offset <= MEM_SIZE - 4);
    assert(held && mapped && !logged && allowed[offset / 4]);
    reads++; accesses[offset / 4]++;
    u32 value = *(const u32 *)p;
    if (p == mutate_addr && ++mutate_seen == 1) *(u32 *)p = mutate_value;
    return value;
}
static void msleep(unsigned ms) { assert(ms == 100 && held && mapped && !logged); sleeps++; }
static u64 ktime_get_boottime(void) { return 1000 + sleeps * 100; }
static u64 ktime_to_ms(u64 t) { return t; }
static void mock_log(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void mock_log(const char *fmt, ...)
{
    assert(!held && !mapped);
    logged = true;
    va_list ap; va_start(ap, fmt);
    int n = vsnprintf(logs + loglen, sizeof(logs) - loglen, fmt, ap); va_end(ap);
    assert(n >= 0 && (size_t)n < sizeof(logs) - loglen); loglen += n;
}
#define pr_info(fmt, ...) mock_log(pr_fmt(fmt), ##__VA_ARGS__)
#define pr_warn(fmt, ...) mock_log(pr_fmt(fmt), ##__VA_ARGS__)

/* ACTUAL DIAGNOSTIC */

static void reset(unsigned count, u32 table)
{
    assert(!held && !mapped && !allocated && !refs);
    memset(memory, 0, sizeof(memory)); memset(allowed, 0, sizeof(allowed)); memset(accesses, 0, sizeof(accesses));
    reads = refs = maps = unmaps = claims = releases = allocations = frees = sleeps = 0;
    logged = false; loglen = 0; logs[0] = 0; fault = 0;
    mutate_addr = NULL; mutate_seen = 0;
    resource = (struct resource){.start = 0x15700000, .end = 0x15757fff, .flags = IORESOURCE_MEM};
    memory[(INIT_OFF + 8) / 4] = table; memory[(INIT_OFF + 24) / 4] = count;
    allowed[(INIT_OFF + 8) / 4] = allowed[(INIT_OFF + 24) / 4] = 1;
    if (count <= 16 && table % 4 == 0 && table <= MEM_SIZE && count <= (MEM_SIZE - table) / 72)
        for (unsigned i = 0; i < count * 18; i++) {
            allowed[table / 4 + i] = 1;
            memory[table / 4 + i] = 0x60000000U + i;
        }
}
static void clean(void)
{ assert(!held && !mapped && !allocated && !refs); cases++; }

static int invoke(void)
{
    u32 before[MEM_SIZE / 4];
    memcpy(before, memory, sizeof(before));
    int ret = shiba_acpm_snapshot_init();
    if (mutate_addr && mutate_seen)
        before[((uintptr_t)mutate_addr - (uintptr_t)memory) / 4] = mutate_value;
    assert(!memcmp(before, memory, sizeof(before)));
    return ret;
}

int main(void)
{
    reset(2, TABLE_OFF);
    assert(invoke() == 0);
    assert(reads == 80 && sleeps == 1 && maps == 1 && unmaps == 1);
    assert(claims == 1 && releases == 1 && allocations == 1 && frees == 1);
    assert(strstr(logs, "complete samples=2 channels=2,2"));
    for (unsigned i = 0; i < MEM_SIZE / 4; i++)
        assert(accesses[i] == (i == (INIT_OFF + 8) / 4 || i == (INIT_OFF + 24) / 4 ? 4U : allowed[i] * 2));
    clean();

    for (int value = 1; value <= 13; value++) {
        reset(2, TABLE_OFF); fault = value;
        int ret = invoke();
        assert(value == 1 ? ret == 0 : ret < 0);
        assert(!strstr(logs, "complete samples=") && !reads && !sleeps);
        if (value <= 10) assert(!allocations && !claims && !maps);
        if (value <= 12) assert(!maps);
        if (value == 13) assert(claims == 1 && releases == 1 && maps == 1 && !unmaps);
        clean();
    }
    for (unsigned count = 0; count <= 16; count++)
        for (unsigned edge = 0; edge < 2; edge++) {
            reset(count, edge ? MEM_SIZE - count * 72 : TABLE_OFF);
            assert(invoke() == 0);
            assert(reads == 8 + 2 * count * 18 && sleeps == 1);
            assert(strstr(logs, "complete samples=2"));
            unsigned lines = 0;
            for (size_t i = 0; i < loglen; i++) lines += logs[i] == '\n';
            assert(lines == 3 + count * 6 && lines <= 99);
            clean();
        }
    const u32 bad_count[] = {17, UINT32_MAX};
    for (unsigned i = 0; i < 2; i++) {
        reset(bad_count[i], TABLE_OFF);
        assert(invoke() == -E2BIG);
        assert(reads == 4 && !strstr(logs, "descriptor=") && !strstr(logs, "complete samples="));
        clean();
    }
    const u32 bad_table[] = {TABLE_OFF + 1, MEM_SIZE + 4, UINT32_MAX, MEM_SIZE - 4};
    for (unsigned i = 0; i < 4; i++) {
        reset(1, bad_table[i]);
        assert(invoke() == -EINVAL);
        assert(reads == 4 && !strstr(logs, "descriptor=") && !strstr(logs, "complete samples="));
        clean();
    }
    reset(16, MEM_SIZE - 16 * 72 + 4);
    assert(invoke() == -EINVAL && reads == 4);
    clean();
    reset(2, TABLE_OFF); memory[(INIT_OFF + 24) / 4] = 1;
    mutate_addr = &memory[(INIT_OFF + 24) / 4]; mutate_value = 2;
    assert(invoke() == -EAGAIN);
    assert(strstr(logs, "count=1 result=-11") && !strstr(logs, "complete samples="));
    clean();
    reset(1, TABLE_OFF);
    for (unsigned i = 0; i < 18; i++) {
        allowed[(TABLE_OFF + 0x100) / 4 + i] = 1;
        memory[(TABLE_OFF + 0x100) / 4 + i] = 0x70000000U + i;
    }
    mutate_addr = &memory[(INIT_OFF + 8) / 4]; mutate_value = TABLE_OFF + 0x100;
    assert(invoke() == -EAGAIN && !strstr(logs, "complete samples="));
    clean();
    reset(1, TABLE_OFF);
    mutate_addr = &memory[TABLE_OFF / 4]; mutate_value = 0x11223344;
    assert(invoke() == 0);
    assert(strstr(logs, "values=60000000,") && strstr(logs, "values=11223344,"));
    clean();
    const u32 offsets[] = {0, 1, 4, INIT_OFF, MEM_SIZE - 4, MEM_SIZE, MEM_SIZE + 4, UINT32_MAX};
    const u32 counts[] = {0, 1, 16, 17, UINT32_MAX};
    const size_t strides[] = {0, 1, 4, 28, 72, SIZE_MAX};
    for (unsigned i = 0; i < ARRAY_SIZE(offsets); i++)
        for (unsigned j = 0; j < ARRAY_SIZE(counts); j++)
            for (unsigned n = 0; n < ARRAY_SIZE(strides); n++) {
                __uint128_t end = (__uint128_t)offsets[i] + (__uint128_t)counts[j] * strides[n];
                bool expected = offsets[i] % 4 == 0 && end <= MEM_SIZE;
                assert(shiba_acpm_range(offsets[i], counts[j], strides[n]) == expected);
                cases++;
            }
    printf("%u ACPM snapshot cases passed\n", cases);
    return 0;
}
