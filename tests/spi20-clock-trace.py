"""Exercise the actual SPI20 clock sampler with modeled DT, PMU and CMU."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
path = root / "drivers/soc/samsung/shiba-spi20-clock.c"
if not path.exists():
    raise SystemExit("SPI20 clock observer is missing")
source = "\n".join(line for line in path.read_text().splitlines()
                   if not line.startswith("#include"))
header = (root / "include/linux/soc/samsung/shiba.h").read_text()
phases = re.search(r"enum shiba_spi20_clock_phase \{.*?\n\};", header, re.S).group()

prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
typedef unsigned long resource_size_t;
#define __iomem
#define IS_ENABLED(option) 0
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define BIT(n) (1U << (n))
#define GENMASK(high, low) ((~0u << (low)) & (~0u >> (31 - (high))))
#define SZ_32K 0x8000
#define SZ_64K 0x10000
#define IORESOURCE_MEM 0x200
#define GFP_KERNEL 0
#define EPROBE_DEFER 517
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define ERR_CAST(p) ((void *)(p))
#define DEFINE_RES_MEM_NAMED(base, size, label) { base, base + size - 1, IORESOURCE_MEM }

struct shiba_spi20_clock_trace;
struct device { int unused; };
struct device_node { unsigned int id; };
struct regmap { int unused; };
struct resource { resource_size_t start, end; unsigned long flags; };
static struct device dev;
static struct device_node stock = {0}, domain = {1}, pmu = {2};
static struct regmap map;
static u32 cmu[SZ_32K / sizeof(u32)];
static const unsigned int clock_offsets[] = {
    0x30cc, 0x20fc, 0x2100, 0x2120, 0x20bc, 0x101c,
    0x181c, 0x0680, 0x1000, 0x0620, 0x0600,
};
static struct {
    unsigned int refs, gets, maps, reads, power_reads, top_reads, info, warnings;
    int fault;
    u32 power[2];
} f;

static bool of_machine_is_compatible(const char *compatible)
{
    assert(!strcmp(compatible, "google,ZUMA SHIBA"));
    return f.fault != 1;
}

static struct device_node *of_find_node_by_path(const char *path)
{
    bool is_spi = !strcmp(path, "/spi@111D0000");
    assert(is_spi || !strcmp(path, "/system-controller@15460000"));
    if (is_spi ? f.fault == 2 : f.fault == 6)
        return NULL;
    f.refs++;
    return is_spi ? &stock : &pmu;
}

static struct device_node *of_parse_phandle(struct device_node *node, const char *prop, int i)
{
    assert(node == &stock && i == 0 && !strcmp(prop, "power-domains"));
    if (f.fault == 3)
        return NULL;
    f.refs++;
    return &domain;
}

static void put_node(struct device_node **node)
{
    if (*node) {
        assert(f.refs);
        f.refs--;
    }
}
#define __free(name) __attribute__((cleanup(put_node)))

static bool of_device_is_available(struct device_node *node)
{
    return node != NULL;
}

static bool of_device_is_compatible(struct device_node *node, const char *name)
{
    if (node == &domain) {
        assert(!strcmp(name, "samsung,exynos-pd"));
        return true;
    }
    assert(node == &pmu);
    if (!strcmp(name, "syscon"))
        return f.fault == 8;
    assert(!strcmp(name, "google,zuma-pmu"));
    return f.fault != 7;
}

static int of_property_read_u32(struct device_node *node, const char *key, u32 *value)
{
    assert(node == &domain && !strcmp(key, "cmu_id"));
    *value = f.fault == 5 ? 0x11008000 : 0x11000000;
    return 0;
}

static int of_address_to_resource(struct device_node *node, int index, struct resource *res)
{
    assert(index == 0 && (node == &domain || node == &pmu));
    unsigned long start = node == &domain ? 0x15462a80 : 0x15460000;
    unsigned long size = node == &domain ? 0x20 : 0x10000;
    *res = (struct resource){ start, start + size - 1, IORESOURCE_MEM };
    if (node == &domain && f.fault == 4)
        res->end--;
    return 0;
}

static unsigned long resource_type(const struct resource *res) { return res->flags; }
static resource_size_t resource_size(const struct resource *res) { return res->end - res->start + 1; }

static struct regmap *exynos_get_pmu_regmap_by_phandle(struct device_node *node, const char *name)
{
    assert(node == &pmu && !name);
    f.gets++;
    return f.fault == 9 ? ERR_PTR(-EPROBE_DEFER) : &map;
}

static void *devm_kzalloc(struct device *device, size_t size, int flags)
{
    static uint64_t memory[64];
    assert(device == &dev && size <= sizeof(memory) && flags == GFP_KERNEL);
    memset(memory, 0, sizeof(memory));
    return memory;
}

static void *devm_ioremap_resource(struct device *device, const struct resource *res)
{
    assert(device == &dev && res->start == 0x11000000 && resource_size(res) == SZ_32K);
    f.maps++;
    return f.fault == 10 ? ERR_PTR(-EBUSY) : cmu;
}

static int regmap_read(struct regmap *regmap, unsigned int reg, unsigned int *value)
{
    assert(regmap == &map && reg == 0x2a84 && f.power_reads < 2);
    unsigned int i = f.power_reads++;
    if (f.fault == 11 + (int)i)
        return -EIO;
    *value = f.power[i];
    return 0;
}

static u32 readl(void *address)
{
    assert(f.power_reads == 1 && (f.power[0] & 1));
    assert(f.reads < ARRAY_SIZE(clock_offsets));
    unsigned int offset = clock_offsets[f.reads++];
    assert(address == (char *)cmu + offset);
    return 0xa0000000 | offset;
}

static void writel(u32 value, void *address) { assert(!"unexpected clock observation write"); }
#define readl_poll_timeout_atomic(address, value, cond, delay, timeout) \
    ((value) = readl(address), (cond) ? 0 : -ETIMEDOUT)

struct shiba_spi20_top_snapshot {
    u32 mux, div, gate, pll_con3, pll_con8, oscillator;
};

static __attribute__((unused)) int shiba_spi20_top_sample(struct shiba_spi20_top_snapshot *state)
{
    assert(f.power_reads == 1 && f.reads == ARRAY_SIZE(clock_offsets));
    f.top_reads++;
    state->oscillator = 24576000;
    return f.fault == 13 ? -EAGAIN : 0;
}

static void dev_info(struct device *device, const char *fmt, ...) { assert(device == &dev); f.info++; }
static void dev_warn(struct device *device, const char *fmt, ...) { assert(device == &dev); f.warnings++; }
static void dev_err(struct device *device, const char *fmt, ...) { assert(!"unexpected clock observation error"); }
"""

suffix = r"""
int main(void)
{
    for (int fault = 0; fault <= 10; fault++) {
        memset(&f, 0, sizeof(f));
        f.fault = fault;
        struct shiba_spi20_clock_trace *trace = shiba_spi20_clock_init(&dev, 0x111d0000);
        assert(f.refs == 0 && !f.reads && !f.power_reads);
        if (fault) {
            assert(IS_ERR(trace));
            assert(f.maps == (fault == 10));
            if (fault == 9)
                assert(PTR_ERR(trace) == -EPROBE_DEFER);
        } else {
            assert(!IS_ERR(trace) && trace && f.maps == 1 && f.gets == 1);
        }
    }
    f.fault = 0;
    assert(IS_ERR(shiba_spi20_clock_init(&dev, 0x111d1000)));
    struct shiba_spi20_clock_trace *trace = shiba_spi20_clock_init(&dev, 0x111d0000);
    assert(!IS_ERR(trace));
    for (int fault = 0; fault < 6; fault++) {
        int result[] = {0, -EIO, -EIO, -EHOSTDOWN, -EAGAIN, 0};
        memset(&f, 0, sizeof(f));
        f.power[0] = fault == 3 ? 0 : 1;
        f.power[1] = fault == 4 ? 3 : 1;
        if (fault == 1 || fault == 2)
            f.fault = 10 + fault;
        if (fault == 5)
            f.fault = 13;
        for (int phase = SHIBA_SPI20_CLOCK_BEFORE; phase <= SHIBA_SPI20_CLOCK_END; phase++) {
            f.power_reads = f.reads = 0;
            shiba_spi20_clock_sample(trace, phase);
            assert(trace->samples[phase].ret == result[fault]);
            assert(f.power_reads == (fault == 1 || fault == 3 ? 1 : 2));
            assert(f.reads == (fault == 1 || fault == 3 ? 0 : ARRAY_SIZE(clock_offsets)));
        }
        assert(f.top_reads == (fault == 1 || fault == 3 ? 0 : 3));
        shiba_spi20_clock_report(trace, &dev, 0x20, 13);
        assert(f.info == (fault == 0 ? 6 : fault == 5 ? 3 : 0));
        assert(f.warnings == (fault ? 3 : 0));
    }
    shiba_spi20_clock_sample(NULL, SHIBA_SPI20_CLOCK_START);
    shiba_spi20_clock_report(NULL, &dev, 0, 13);
    puts("SPI20 clock trace: DT, resource ownership, and power-bracketed CMU reads passed");
}
"""

with tempfile.TemporaryDirectory(prefix="shiba-spi20-clock-") as directory:
    c = Path(directory) / "test.c"
    binary = c.with_suffix("")
    c.write_text("\n".join((prefix, phases, source, suffix)))
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", str(c), "-o", str(binary)],
                   check=True)
    subprocess.run([str(binary)], check=True)

spi = (root / "drivers/spi/spi-s3c64xx.c").read_text()
transfer = re.search(r"static int s3c64xx_spi_transfer_one\(.*?\n\}", spi, re.S).group()
stages = ["SHIBA_SPI20_CLOCK_BEFORE", "s3c64xx_enable_datapath(", "spin_unlock_irqrestore(",
          "SHIBA_SPI20_CLOCK_START", "s3c64xx_wait_for_pio(", "SHIBA_SPI20_CLOCK_END",
          "s3c64xx_flush_fifo(", "shiba_spi20_clock_report("]
positions = [transfer.index(stage) for stage in stages]
assert positions == sorted(positions), "Clock samples must bracket live PIO and precede cleanup"
