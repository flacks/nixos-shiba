#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>

typedef uint32_t u32;
typedef unsigned long long u64;
typedef uint64_t resource_size_t;
#define __iomem
#define __init
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define IORESOURCE_MEM 0x200
#define late_initcall(fn)
struct resource { resource_size_t start, end; unsigned long flags; };
struct device_node { unsigned id; };
static struct device_node nodes[2] = {{0}, {1}};
static u32 registers[0x8000 / 4];
static unsigned fault, reads, maps, unmaps, claims, releases, prints, sleeps, refs, cases;
static bool held, mapped, machine;
static const unsigned expected[] = {0x800, 0x1000, 0x1004, 0x1808, 0x20d4, 0x211c, 0x30c8};

static void output(const char *fmt, ...)
{ assert(!held && !mapped && !refs); prints++; }
#define pr_info(...) output(__VA_ARGS__)
#define pr_warn(...) output(__VA_ARGS__)
static bool of_machine_is_compatible(const char *s)
{ assert(!strcmp(s, "google,ZUMA SHIBA")); return machine; }
static struct device_node *of_find_node_by_path(const char *path)
{
    unsigned id;
    if (!strcmp(path, "/clock-controller@26040000")) id = 0;
    else { assert(!strcmp(path, "/acpm_ipc")); id = 1; }
    if (fault == 1 + id * 10) return NULL;
    refs++; return &nodes[id];
}
static void of_node_put(struct device_node *n) { assert(refs); refs--; }
static bool of_device_is_available(struct device_node *n) { return fault != 2 + n->id * 10; }
static bool of_device_is_compatible(struct device_node *n, const char *s)
{
    assert(!strcmp(s, n->id ? "google,gs-acpm-ipc" : "samsung,zuma-clock"));
    return fault != 3 + n->id * 10;
}
static int of_address_to_resource(struct device_node *n, unsigned i, struct resource *r)
{
    assert(i == 0);
    *r = (struct resource){ .start = n->id ? 0x15110000 : 0x26040000, .flags = IORESOURCE_MEM };
    r->end = r->start + (n->id ? 0x1000 : 0x8000) - 1;
    if (fault == 4 + n->id * 10) return -ERANGE;
    if (fault == 5 + n->id * 10) r->start += 4;
    if (fault == 6 + n->id * 10) r->end++;
    if (fault == 7 + n->id * 10) r->flags = 0x100;
    return 0;
}
static unsigned long resource_type(const struct resource *r) { return r->flags & 0x1f00; }
static resource_size_t resource_size(const struct resource *r) { return r->end - r->start + 1; }
static void *request_mem_region(resource_size_t start, resource_size_t size, const char *name)
{
    assert(!refs && !held && start == 0x15400000 && size == 0x8000);
    claims++;
    if (fault == 21) return NULL;
    held = true; return registers;
}
static void release_mem_region(resource_size_t start, resource_size_t size)
{ assert(held && !mapped && start == 0x15400000 && size == 0x8000); held = false; releases++; }
static void *ioremap(resource_size_t start, resource_size_t size)
{
    assert(held && !mapped && start == 0x15400000 && size == 0x8000); maps++;
    if (fault == 22) return NULL;
    mapped = true; return registers;
}
static void iounmap(void *p) { assert(mapped && p == registers); mapped = false; unmaps++; }
static u32 readl(const void *p)
{
    uintptr_t off = (uintptr_t)p - (uintptr_t)registers;
    assert(held && mapped && reads < 14 && off == expected[reads % 7]);
    assert(prints == 0);
    reads++;
    return *(const u32 *)p;
}
static void msleep(unsigned n)
{
    assert(n == 100 && sleeps == 0 && reads == 7 && prints == 0);
    sleeps++;
    if (fault == 23) registers[0x1000 / 4] ^= 1;
}
static u64 ktime_get_boottime(void) { return sleeps * 100 + 1; }
static u64 ktime_to_ms(u64 n) { return n; }

/* ACTUAL SOURCE */

static void reset(unsigned f)
{
    assert(!refs && !held && !mapped);
    memset(registers, 0, sizeof(registers));
    reads = maps = unmaps = claims = releases = prints = sleeps = 0;
    fault = f; machine = true;
}
int main(void)
{
    reset(0);
    assert(shiba_apm_snapshot_init() == 0);
    assert(reads == 14 && claims == 1 && releases == 1 && maps == 1 && unmaps == 1);
    assert(sleeps == 1 && prints == 17); cases++;
    for (unsigned n = 0; n < 7; n++) {
        reset(0); registers[expected[n] / 4] = UINT32_MAX;
        assert(shiba_apm_snapshot_init() == 0 && reads == 14); cases++;
    }
    reset(23); assert(shiba_apm_snapshot_init() == -EAGAIN && reads == 14);
    assert(!held && !mapped && prints == 17); cases++;
    reset(0); machine = false;
    assert(shiba_apm_snapshot_init() == 0 && !reads && !claims && !prints); cases++;
    const unsigned failures[] = {1,2,3,4,5,6,7,11,12,13,14,15,16,17,21,22};
    for (unsigned i = 0; i < ARRAY_SIZE(failures); i++) {
        reset(failures[i]); assert(shiba_apm_snapshot_init() < 0);
        assert(!reads && !held && !mapped && !refs);
        if (fault < 20) assert(!claims && !maps);
        if (fault == 21) assert(claims == 1 && !releases && !maps);
        if (fault == 22) assert(claims == 1 && releases == 1 && maps == 1 && !unmaps);
        cases++;
    }
    printf("APM bounded clock observer: %u cases passed (UBSan)\n", cases);
    return 0;
}
