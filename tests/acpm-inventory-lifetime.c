/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdarg.h>
#include <stdlib.h>
#define GFP_KERNEL 0
#define IORESOURCE_MEM 1
#define late_initcall(fn)
struct resource { unsigned long start, size, flags; };
struct device_node { int unused; };
static struct device_node node;
static unsigned int failure, allocated, freed, reserved, mapped, node_refs;
static unsigned int requests, releases, maps, unmaps, output, complete_output;
static u64 now = 100;
static bool of_machine_is_compatible(const char *name)
{ assert(!strcmp(name, "google,ZUMA SHIBA")); return failure != 1; }
static struct device_node *of_find_node_by_path(const char *path)
{ assert(!strcmp(path, "/acpm_ipc")); if (failure == 2) return NULL; node_refs++; return &node; }
static bool of_device_is_available(struct device_node *np)
{ assert(np == &node); return failure != 3; }
static bool of_device_is_compatible(struct device_node *np, const char *name)
{ assert(np == &node && !strcmp(name, "google,gs-acpm-ipc")); return failure != 4; }
static int of_property_read_u32(struct device_node *np, const char *name, u32 *value)
{ assert(np == &node && !strcmp(name, "initdata-base")); *value = failure == 6 ? 0 : 0xa000; return failure == 5 ? -ENOENT : 0; }
static int of_address_to_resource(struct device_node *np, unsigned int index, struct resource *r)
{ assert(np == &node && index == 1); *r = (struct resource){0x15700000,0x58000,IORESOURCE_MEM};
 if (failure == 8) r->start++;
 if (failure == 9) r->size++;
 if (failure == 10) r->flags = 0;
 return failure == 7 ? -EINVAL : 0; }
static void of_node_put(struct device_node *np) { assert(np == &node && node_refs); node_refs--; }
static unsigned long resource_size(const struct resource *r) { return r->size; }
static unsigned long resource_type(const struct resource *r) { return r->flags; }
static void *kcalloc(unsigned int n, size_t size, int flags)
{ if (failure == 11) return NULL; allocated++; return calloc(n, size); }
static void kfree(void *p) { assert(p && allocated > freed); freed++; free(p); }
static void *request_mem_region(unsigned long start, unsigned long size, const char *name)
{ assert(start == 0x15700000 && size == 0x58000 && !reserved); requests++;
 if (failure == 12) return NULL;
 reserved++; return &node; }
static void *ioremap(unsigned long start, unsigned long size)
{ assert(start == 0x15700000 && size == 0x58000 && reserved && !mapped); maps++;
 if (failure == 13) return NULL;
 mapped++; return memory; }
static void iounmap(void *base) { assert(base == memory && mapped && reserved); mapped--; unmaps++; }
static void release_mem_region(unsigned long start, unsigned long size)
{ assert(!mapped && reserved && start == 0x15700000 && size == 0x58000); reserved--; releases++; }
static u64 ktime_get_boottime(void) { return now; }
static u64 ktime_to_ms(u64 time) { return time; }
static void msleep(unsigned int ms) { assert(ms == 100 && mapped && reserved); now += ms; }
static void emit(const char *fmt, ...)
{ assert(!mapped && !reserved); output++; if (strstr(fmt, "complete samples")) complete_output++; }
#define pr_info(...) emit(__VA_ARGS__)
#define pr_warn(...) emit(__VA_ARGS__)
/* ACTUAL INVENTORY */
int main(void)
{
 assert(!shiba_acpm_inventory_init());
 assert(allocated == 1 && freed == 1 && requests == 1 && releases == 1);
 assert(maps == 1 && unmaps == 1 && reads == 8 && complete_output == 1);
 assert(!node_refs && !reserved && !mapped);
 for (failure = 1; failure <= 13; failure++) {
  allocated = freed = requests = releases = maps = unmaps = reads = output = complete_output = 0;
  int ret = shiba_acpm_inventory_init();
  assert(failure == 1 ? ret == 0 : ret < 0);
  assert(!node_refs && !reserved && !mapped && !reads && !complete_output);
  assert(allocated == freed);
  assert(releases == (failure == 13));
  assert(!unmaps);
 }
 puts("inventory actual resource/init lifetime and13 failures pass");
 return 0;
}
