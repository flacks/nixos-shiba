"""Compile the real Shiba display handoff probe with instrumented MMIO.

The default mode provides readl() and no write API. The trigger mode permits
exactly one writel() to TRIG_CON after both samples, and only from 0x3070.
It rejects reads outside the allowlist, reads before both regions are
reserved and mapped, repeated reads in one sample, and cleanup that leaves a
reservation, mapping or DT reference.
Argument: shiba-display-handoff-probe.c [--trigger]
"""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile


path = Path(sys.argv[1])
stock_fb = sys.argv[2:] == ["--stock-fb"]
trigger = stock_fb or sys.argv[2:] == ["--trigger"]
if sys.argv[2:] not in ([], ["--trigger"], ["--stock-fb"]):
    raise SystemExit("usage: display-handoff-probe.py DRIVER.c [--trigger|--stock-fb]")
raw = path.read_bytes()
source = "\n".join(
    line for line in raw.decode().splitlines() if not line.startswith("#include")
)

DPP = 0x19900000
DECON = 0x19470000
ALLOWED = {
    (0, 0x18), (0, 0x40), (0, 0x44), (0, 0x48),
    (1, 0x20), (1, 0x30),
}
EXPECTED_VALUES = {
    (0, 0x18): 0x01400040,   # 1080 x 2400, 4 bytes per pixel.
    (0, 0x40): 0xfac00000,   # ABL splash base observed in its disassembly.
    (0, 0x44): 0,
    (0, 0x48): 0,
    (1, 0x20): 0x00000133,   # Running command-mode DECON, family reference.
    (1, 0x30): 0x00003070,   # Trigger masked at handover, family reference.
}


prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef unsigned long long u64;
typedef unsigned long resource_size_t;
#define __init
#define __initconst
#define __iomem
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define IORESOURCE_MEM 0x200
#define late_initcall(fn)
CONFIG_TRIGGER_DEFINE
#define DPP 0x19900000
#define DECON 0x19470000
struct device_node { int index; };
struct resource { resource_size_t start, end, flags; };
static struct device_node nodes[2];
static struct resource reserved;
static unsigned char memory[2][0x1000];
static unsigned int reads[2][0x400], writes[2][0x400], requests, maps, sleeps;
static unsigned int write_count;
static u32 trig_register;
static bool held[2], mapped[2];
static int refs[2], fault, scenario;
static const resource_size_t bases[] = {0x19900000, 0x19470000};
static const resource_size_t region_sizes[] = {0x1000, 0x6000};

static bool of_machine_is_compatible(const char *s) {
    assert(!strcmp(s, "google,ZUMA SHIBA"));
    return fault != 1;
}
static struct device_node *get_node(int i) {
    nodes[i].index = i;
    refs[i]++;
    return &nodes[i];
}
static struct device_node *of_find_node_by_path(const char *s) {
    int i;
    if (!strcmp(s, "/drmdpp@19900000"))
        i = 0;
    else {
        assert(!strcmp(s, "/drmdecon@19470000"));
        i = 1;
    }
    if (fault == 2 + i)
        return NULL;
    return get_node(i);
}
static void of_node_put(struct device_node *n) {
    if (!n)
        return;
    assert(refs[n->index] > 0);
    refs[n->index]--;
}
static int of_address_to_resource(struct device_node *n, int index,
                                  struct resource *res) {
    assert(index == 0);
    res->start = bases[n->index];
    res->end = bases[n->index] + region_sizes[n->index] - 1;
    res->flags = fault == 4 ? 0x100 : IORESOURCE_MEM;
    return fault == 5 ? -ENODEV : 0;
}
static struct resource *request_mem_region(resource_size_t start,
                                           resource_size_t size,
                                           const char *name) {
    int i = start == DPP ? 0 : 1;
    assert(start == bases[i] && size == region_sizes[i]);
    assert(!strcmp(name, "shiba-display-probe"));
    assert(!held[i]);
    if (fault == 6 + i)
        return NULL;
    requests++;
    held[i] = true;
    reserved.start = start;
    reserved.end = start + size - 1;
    return &reserved;
}
static void release_mem_region(resource_size_t start, resource_size_t size) {
    int i = start == DPP ? 0 : 1;
    assert(held[i] && size == region_sizes[i]);
    held[i] = false;
}
static void msleep(unsigned int ms) { assert(ms == 100); sleeps++; }
static u64 ktime_get_boottime(void);
static u64 ktime_to_ms(u64 ns);
static int pr_info(const char *fmt, ...) { (void)fmt; return 0; }
static int pr_warn(const char *fmt, ...) { (void)fmt; return 0; }

static void __iomem *ioremap(resource_size_t start, resource_size_t size) {
    int i = start == DPP ? 0 : 1;
    assert(held[i] && size == region_sizes[i] && !mapped[i]);
    if (fault == 8 + i)
        return NULL;
    mapped[i] = true;
    maps++;
    return memory[i];
}
static void iounmap(void __iomem *p) {
    int i = p == memory[0] ? 0 : 1;
    assert(mapped[i]);
    mapped[i] = false;
}

static u32 expected_value(int i, unsigned int offset) {
    if (i == 0) {
        if (offset == 0x18) return 0x01400040;
        if (offset == 0x40) return 0xfac00000;
        return 0;
    }
    return offset == 0x20 ? 0x00000133 : 0x00003070;
}

static unsigned int resource_type(const struct resource *r) {
    return r->flags & 0x300;
}
static resource_size_t resource_size(const struct resource *r) {
    return r->end - r->start + 1;
}

static bool allowed(int i, unsigned int offset) {
    if (i == 0)
        return offset == 0x18 || offset == 0x40 ||
               offset == 0x44 || offset == 0x48;
    return offset == 0x20 || offset == 0x30;
}

static u32 readl(const void __iomem *p) {
    int i = (const unsigned char *)p >= memory[1] ? 1 : 0;
    unsigned int offset = (const unsigned char *)p - memory[i];
    assert(held[i] && mapped[i]);
    assert(offset < 0x400 && allowed(i, offset));
    reads[i][offset]++;
#ifdef CONFIG_SHIBA_STOCK_SIMPLEFB
    if (i == 0 && offset == 0x18) return 0;
    if (i == 0 && offset == 0x40 && fault == 22 && !sleeps) return 0xfad00000;
    if (i == 0 && offset == 0x40 && fault == 23 && sleeps) return 0xfad00000;
#endif
    if (i == 1 && offset == 0x20 && fault == 10)
        return 0x0132;
    if (i == 1 && offset == 0x30 && fault == 11)
        return 0x2070;
    if (i == 1 && offset == 0x30 && write_count)
        return trig_register;
    return expected_value(i, offset);
}
'''

trigger_source = r'''
static u32 written_value;
static void writel(u32 value, void __iomem *p) {
    int i = (const unsigned char *)p >= memory[1] ? 1 : 0;
    unsigned int offset = (const unsigned char *)p - memory[i];
    assert(held[i] && mapped[i]);
    assert(i == 1 && offset == 0x30);
    write_count++;
    written_value = value;
    trig_register = fault == 12 ? 0x3060 : value;
}
'''

tail = r'''
static u64 ktime_get_boottime(void) {
    static u64 now;
    now += 100000000ULL;
    return now;
}
static u64 ktime_to_ms(u64 ns) { return ns / 1000000; }

static void reset(int f) {
    int i, j;
    fault = f;
    requests = maps = sleeps = 0;
    memset(held, 0, sizeof(held));
    memset(mapped, 0, sizeof(mapped));
    memset(refs, 0, sizeof(refs));
    memset(reads, 0, sizeof(reads));
    for (i = 0; i < 2; i++)
        for (j = 0; j < 0x400; j++)
            memory[i][j] = 0;
    CONFIG_TRIGGER_RESET
}

static void expect_failure(int f, int code) {
    int i;
    reset(f);
    assert(shiba_display_handoff_probe_init() == code);
#ifdef CONFIG_SHIBA_STOCK_SIMPLEFB
    assert(registered == (f == 24));
    assert(write_count == (f == 12 || f == 24));
#endif
    for (i = 0; i < 2; i++)
        assert(!held[i] && !mapped[i] && !refs[i]);
}

static void expect_success(void) {
    int i, j;
    reset(0);
    assert(shiba_display_handoff_probe_init() == 0);
    assert(requests == 2 && maps == 2 && sleeps == 1);
    for (i = 0; i < 2; i++)
        for (j = 0; j < 0x400; j++)
            assert(reads[i][j] ==
                   (allowed(i, j) ? 2u + CONFIG_TRIGGER_EXTRA_READ(i, j) : 0));
    for (i = 0; i < 2; i++)
        assert(!held[i] && !mapped[i] && !refs[i]);
    CONFIG_TRIGGER_SUCCESS
}

int main(void) {
    expect_success();
    reset(1);
    assert(shiba_display_handoff_probe_init() == 0);
    assert(requests == 0 && refs[0] == 0 && refs[1] == 0);
    expect_failure(2, -ENODEV);
    expect_failure(3, -ENODEV);
    expect_failure(4, -EINVAL);
    expect_failure(5, -ENODEV);
    expect_failure(6, -EBUSY);
    expect_failure(7, -EBUSY);
    expect_failure(8, -ENOMEM);
    expect_failure(9, -ENOMEM);
    CONFIG_TRIGGER_CASES
    return 0;
}
'''

with tempfile.TemporaryDirectory(prefix="shiba-display-probe-") as directory:
    directory = Path(directory)
    define = "#define CONFIG_SHIBA_DISPLAY_TRIGGER_UNMASK 1" if trigger else ""
    extra = (
        "#define CONFIG_TRIGGER_EXTRA_READ(i, j) ((i) == 1 && (j) == 0x30)"
        if trigger else
        "#define CONFIG_TRIGGER_EXTRA_READ(i, j) 0"
    )
    if trigger:
        reset = "write_count = 0;\n    written_value = 0;\n    trig_register = 0;"
        success = (
            "assert(write_count == 1 && written_value == 0x3061);"
        )
        cases = (
            "expect_failure(10, -EINVAL);\n"
            "    expect_failure(11, -EINVAL);\n"
            "    expect_failure(12, -EIO);"
        )
    else:
        reset = ""
        success = ""
        cases = ""
    if stock_fb:
        define += "\n#define CONFIG_SHIBA_STOCK_SIMPLEFB 1"
        stub = Path(__file__).with_name("shiba-stock-simplefb.c").read_text()
        driver = path.with_name("shiba-stock-simplefb.c").read_text()
        source = stub + "\n" + "\n".join(line for line in driver.splitlines()
                                           if not line.startswith("#include")) + "\n#undef pr_fmt\n" + source
        reset += """
    registered = 0;
    shiba_scanout_reserved = false;
    initial_boot_params = fault == 13 ? NULL : &panel;
    shiba_reserve_scanout();
    assert(shiba_scanout_reserved == (fault < 13 || fault > 21));
    """
        success += " assert(registered == 1);"
        cases += """
    for (int f = 13; f <= 23; f++) expect_failure(f, -EINVAL);
    expect_failure(24, -EBUSY);"""
    text = (
        prefix.replace("CONFIG_TRIGGER_DEFINE", define + "\n" + extra)
        + (trigger_source if trigger else "")
        + source
        + tail
        .replace("CONFIG_TRIGGER_RESET", reset)
        .replace("CONFIG_TRIGGER_SUCCESS", success)
        .replace("CONFIG_TRIGGER_CASES", cases)
    )
    program = directory / "probe.c"
    binary = directory / "probe"
    program.write_text(text)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1",
                    "-Wno-unused-function", "-Wno-unused-variable",
                    "-o", str(binary), str(program)], check=True)
    result = subprocess.run([str(binary)])
    if result.returncode:
        raise SystemExit(
            f"probe assertion failed ({result.returncode}); source kept at {program}"
        )
    # keep the program for inspection on assertion failures

cases = 26 if stock_fb else 14 if trigger else 9
print(
    f"{cases} DT/resource/MMIO/cleanup cases passed; 6-register allowlist, "
    + ("one TRIG_CON unmask" if trigger else "no writes")
)
print(json.dumps({
    "source_sha256": hashlib.sha256(raw).hexdigest(),
    "cases": cases,
    "registers": 6,
    "trigger_write": trigger,
    "hardware_verified": False,
}))
