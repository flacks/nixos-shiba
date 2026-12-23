# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the stock noirq observer with synthetic PMU and PM core events."""
from pathlib import Path
import subprocess
import tempfile

from isolation_trace import classify, read_events

source = Path(__file__).with_name("isolation-observer.c").read_text()
assert not any(op in source for op in ("writel", "writeb", "regmap_write", "regmap_update_bits"))
body = "\n".join(line for line in source.splitlines() if not line.startswith("#include"))
model = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <string.h>
#define __iomem
#define __init
#define U32_MAX UINT32_MAX
#define PM_EVENT_SUSPEND 2
#define PM_EVENT_RESUME 16
#define PM_SUSPEND_MEM 3
#define late_initcall(fn)
#define pr_notice printf
#define pr_err printf
typedef uint32_t u32;
struct device_node { int refs; } node, pmu;
struct device { struct device_node *of_node; const char *name; };
struct resource { u32 start, size; };
static int fail, hooks, reads, mapped;
static u32 word;
static const char *dev_name(struct device *dev) { return dev->name; }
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
static void iounmap(void *ptr) { assert(ptr == &word && mapped-- == 1 && !hooks); }
static u32 readl(void *ptr) { assert(mapped && ptr == &word); reads++; return word; }
static int hook(int i)
{
    assert(hooks == i);
    if (fail == i + 12) return -EINVAL;
    hooks++;
    return 0;
}
#define register_trace_device_pm_callback_start(fn, data) hook(0)
#define register_trace_device_pm_callback_end(fn, data) hook(1)
#define register_trace_suspend_resume(fn, data) hook(2)
#define unregister_trace_device_pm_callback_start(fn, data) assert(hooks-- == 1)
#define unregister_trace_device_pm_callback_end(fn, data) assert(hooks-- == 2)
#define tracepoint_synchronize_unregister() assert(!hooks)
"""
test = r"""
int main(void)
{
    struct device port = {&node, "13120000.pcie"}, other = {&pmu, "13120000.pcie"};
    struct device child = {&node, "other"};
    for (fail = 1; fail <= 14; fail++) {
        assert(shiba_isolation_init() < 0);
        assert(!mapped && !hooks && !node.refs && !pmu.refs);
    }
    fail = 0;
    assert(!shiba_isolation_init() && mapped && hooks == 3);
    for (int i = 0; i < 5; i++) shiba_boundary(NULL, "resume_console", PM_SUSPEND_MEM, false);
    for (int i = 0; i < SHIBA_LIMIT + 2; i++) {
        int start = reads;
        word = 0x4c1;
        shiba_boundary(NULL, "dpm_suspend_noirq", PM_EVENT_SUSPEND, true);
        shiba_begin(NULL, &other, "noirq driver ", PM_EVENT_SUSPEND);
        shiba_begin(NULL, &child, "noirq driver ", PM_EVENT_SUSPEND);
        shiba_begin(NULL, &port, "late bus ", PM_EVENT_SUSPEND);
        shiba_begin(NULL, &port, NULL, PM_EVENT_SUSPEND);
        shiba_begin(NULL, &port, "noirq bus ", PM_EVENT_RESUME);
        shiba_end(NULL, &port, 0);
        if (i != 1) {
            shiba_begin(NULL, &port, "noirq bus ", PM_EVENT_SUSPEND);
            shiba_end(NULL, &other, -EIO);
            if (i != 4) word = i == 5 ? 0xc0 : 0x4c0;
            shiba_end(NULL, &port, 0);
        }
        shiba_boundary(NULL, "dpm_suspend_noirq", PM_EVENT_SUSPEND, false);
        int previous = reads;
        if (i != 2) {
            shiba_boundary(NULL, "machine_suspend", PM_SUSPEND_MEM, true);
            if (i == 6) word = 0xc0;
            shiba_boundary(NULL, "machine_suspend", PM_SUSPEND_MEM, false);
        }
        assert(reads == previous);
        shiba_boundary(NULL, "dpm_resume_noirq", PM_EVENT_RESUME, true);
        shiba_begin(NULL, &port, "noirq driver ", PM_EVENT_RESUME);
        word |= 1;
        shiba_end(NULL, &port, i == 3 ? -EIO : 0);
        shiba_boundary(NULL, "dpm_resume_noirq", PM_EVENT_RESUME, false);
        assert(reads - start == (i >= SHIBA_LIMIT ? 0 : i == 1 ? 6 : 8));
        if (i % 2) {
            shiba_boundary(NULL, "resume_console", PM_SUSPEND_MEM, true);
            shiba_boundary(NULL, "resume_console", PM_SUSPEND_MEM, false);
        }
    }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "isolation"
    subprocess.run(["cc", "-Wall", "-Werror", "-O2", "-x", "c", "-", "-o", exe],
                   input=model + body + "\n" + test, text=True, check=True)
    records = subprocess.check_output([exe]).splitlines()

assert records[1:5] == [f"shiba-noirq early {i}".encode() for i in range(1, 5)]
records = [row for row in records if row.startswith(b"shiba-iso ")]
events = read_events([b"unrelated"] + [b"[  1.0] " + line for line in records])
assert len(events) == 32
assert [classify(*event) for event in events[:7]] == [
    "bit 10 set through isolation and return", "missing noirq callback",
    "no complete machine call", "callback error", "no isolation transition in suspend callback",
    "bit 10 first observed clear at sample 3", "bit 10 first observed clear at sample 5"]

# Check the complete eight-word sequence independently of the formatter.
baseline = (0x4c1, 0x4c1, 0x4c0, 0x4c0, 0x4c0, 0x4c0, 0x4c1, 0x4c1)
assert events[0] == (baseline, (0, 0), (1, 1))
assert classify(baseline, (0, 0), (2, 1)) == "no complete machine call"
for index, word, expected in (
        (1, 0xc1, "bit 10 already clear"),
        (3, 0xffffffff, "invalid PMU word"),
        (4, 0x4c1, "isolation interval incomplete"),
        (6, 0x4c0, "isolation interval incomplete"),
        (7, 0xc1, "bit 10 first observed clear at sample 8")):
    changed = list(baseline)
    changed[index] = word
    assert classify(changed, (0, 0), (1, 1)) == expected

for bad in (records[1:], records[:1], records[:1] + records[2:], records + records[:1],
            [records[0], records[1][:-2]], [records[0], records[1].replace(b"mem 1", b"mem 0")]):
    try:
        read_events(bad)
    except ValueError:
        continue
    raise AssertionError("Invalid isolation trace accepted")
print("WLAN noirq observer passed 14 setup failures, callback filters, capture limit and parser tests.")
