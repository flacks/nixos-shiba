/* SPDX-License-Identifier: GPL-2.0-only */
/* Host model for the two stock channel 1 PMU observers. */
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <string.h>
#define __iomem
#define __init
#define late_initcall(fn)
#define pr_notice printf
#define pr_err printf
typedef uint32_t u32;
struct device_node { int refs; } node, pmu;
struct resource { u32 start, size; };
static int fail, reads, mapped;
static u32 word;
static bool of_machine_is_compatible(const char *s)
{
    assert(!strcmp(s, "google,ZUMA SHIBA"));
    return fail != 1;
}
static struct device_node *of_find_node_by_path(const char *path)
{
    assert(!strcmp(path, "/pcie@13120000"));
    if (fail == 2) return NULL;
    node.refs++;
    return &node;
}
static int of_device_is_compatible(struct device_node *n, const char *s)
{
    assert(n->refs && !strcmp(s, n == &node ? "samsung,exynos-pcie-rc" : "samsung,gs101-pmu"));
    return fail != (n == &node ? 3 : 7);
}
static int of_property_read_u32(struct device_node *n, const char *s, u32 *out)
{
    assert(n == &node && !strcmp(s, "pmu-offset"));
    *out = fail == 4 ? 0x3ecc : 0x3ec8;
    return fail == 5;
}
static struct device_node *of_parse_phandle(struct device_node *n, const char *s, int i)
{
    assert(n == &node && !strcmp(s, "samsung,syscon-phandle") && !i);
    if (fail == 6) return NULL;
    pmu.refs++;
    return &pmu;
}
static int of_address_to_resource(struct device_node *n, int i, struct resource *r)
{
    assert(n == &pmu && !i);
    r->start = fail == 8 ? 0 : 0x15460000;
    r->size = fail == 9 ? 0x1000 : 0x10000;
    return fail == 10;
}
static u32 resource_size(struct resource *r) { return r->size; }
static void of_node_put(struct device_node *n) { if (n) assert(n->refs-- == 1); }
static u32 *ioremap(u32 start, size_t bytes)
{
    assert(start == 0x15463ec8 && bytes == 4 && !mapped);
    if (fail == 11) return NULL;
    mapped++;
    return &word;
}
static u32 readl(void *ptr) { assert(mapped && ptr == &word); reads++; return word; }
