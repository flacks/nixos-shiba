"""Exercise the actual SPI20 divider transaction against modeled hardware."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / "drivers/soc/samsung/shiba-spi20-clock.c").read_text()
header = (root / "include/linux/soc/samsung/shiba.h").read_text()
if "int shiba_spi20_clock_prepare(" not in source:
    raise SystemExit("SPI20 divider transaction is missing")

definitions = [line for line in source.splitlines() if line.startswith(("#define SHIBA_HSI0_STATUS", "#define SHIBA_USI2_DIV"))]
for label, text in (("enum shiba_spi20_clock_phase", header),
                    ("struct shiba_spi20_top_snapshot", header),
                    ("struct shiba_spi20_clock_snapshot", source),
                    ("struct shiba_spi20_clock_trace", source)):
    definitions.append(re.search(label + r" \{.*?\n\};", text, re.S).group())
transaction = source[source.index("static bool shiba_spi20_divider_baseline("):
                     source.index("void shiba_spi20_clock_report(")]

prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
#define __iomem
#define IS_ENABLED(option) 0
#define BIT(n) (1u << (n))
#define GENMASK(high, low) ((~0u << (low)) & (~0u >> (31 - (high))))
struct device { int unused; };
struct regmap { int unused; };
static struct device device;
static struct regmap pmu;
static unsigned char cmu[0x8000];
static struct {
    u32 divider, power;
    int sample_error, top_error, power_error;
    bool changed, wrong_parent, stuck_after_write;
    unsigned int writes, reject_write, samples;
} f;
"""

mocks = r"""
static void shiba_spi20_clock_sample(struct shiba_spi20_clock_trace *trace,
                                      enum shiba_spi20_clock_phase phase)
{
    assert(phase == SHIBA_SPI20_CLOCK_BEFORE);
    f.samples++;
    trace->samples[phase] = (struct shiba_spi20_clock_snapshot) {
        .ret = f.sample_error, .top_ret = f.top_error,
        .mux = 0, .div = f.divider, .peri_user = 0x10,
        .top = {
            .mux = f.wrong_parent ? 2 : 1, .div = 0, .gate = 0x00200000,
            .pll_con3 = 0xa0820400, .pll_con8 = 0, .oscillator = 24576000,
        },
    };
    if (f.changed)
        f.divider ^= BIT(28);
}

static int regmap_read(struct regmap *map, unsigned int reg, u32 *value)
{
    assert(map == &pmu && reg == 0x2a84);
    *value = f.power;
    return f.power_error;
}

static u32 readl(const void *address)
{
    assert(address == cmu + 0x181c && (f.power & 1));
    return f.stuck_after_write && f.writes ? f.divider | BIT(16) : f.divider;
}

static void writel(u32 value, void *address)
{
    assert(address == cmu + 0x181c && (f.power & 1));
    assert((value & ~15u) == (f.divider & ~15u));
    assert((value & 15u) == 15 || (value & 15u) == 0);
    if (++f.writes != f.reject_write)
        f.divider = value;
}

#define readl_poll_timeout_atomic(address, value, cond, delay, timeout) \
    ((value) = readl(address), (cond) ? 0 : -ETIMEDOUT)

static void dev_info(struct device *dev, const char *fmt, ...)
{
    (void)fmt;
    assert(dev == &device);
}

static void dev_err(struct device *dev, const char *fmt, ...)
{
    (void)fmt;
    assert(dev == &device);
}
"""

suffix = r"""
static void seed(void)
{
    memset(&f, 0, sizeof(f));
    f.divider = BIT(24);
    f.power = 1;
}

int main(void)
{
    struct shiba_spi20_clock_trace trace = { .cmu = cmu, .pmu = &pmu };
    assert(shiba_spi20_clock_prepare(NULL, &device) == -ENODEV);
    assert(shiba_spi20_clock_restore(NULL, &device) == 0);
    seed();
    assert(shiba_spi20_clock_prepare(&trace, &device) == 0);
    assert(f.divider == (BIT(24) | 15) && f.writes == 1);
    assert(shiba_spi20_clock_restore(&trace, &device) == 0);
    assert(f.divider == BIT(24) && f.writes == 2);
    assert(shiba_spi20_clock_restore(&trace, &device) == 0 && f.writes == 2);

    seed();
    f.sample_error = -EHOSTDOWN;
    assert(shiba_spi20_clock_prepare(&trace, &device) == -EHOSTDOWN && !f.writes);
    f.sample_error = 0;
    f.top_error = -EAGAIN;
    assert(shiba_spi20_clock_prepare(&trace, &device) == -EAGAIN && !f.writes);
    f.top_error = 0;
    f.wrong_parent = true;
    assert(shiba_spi20_clock_prepare(&trace, &device) == -EOPNOTSUPP && !f.writes);
    f.wrong_parent = false;
    f.divider |= 3;
    assert(shiba_spi20_clock_prepare(&trace, &device) == -EOPNOTSUPP && !f.writes);
    f.divider = BIT(24) | BIT(16);
    assert(shiba_spi20_clock_prepare(&trace, &device) == -EOPNOTSUPP && !f.writes);
    f.divider = BIT(24);
    f.changed = true;
    assert(shiba_spi20_clock_prepare(&trace, &device) == -EAGAIN && !f.writes);

    seed();
    f.reject_write = 1;
    assert(shiba_spi20_clock_prepare(&trace, &device) == -EIO);
    assert(f.divider == BIT(24) && f.writes == 1);

    seed();
    f.reject_write = 2;
    assert(shiba_spi20_clock_prepare(&trace, &device) == 0);
    assert(shiba_spi20_clock_restore(&trace, &device) == -EIO);
    assert(f.writes == 2 && (f.divider & 15) == 15);
    assert(shiba_spi20_clock_prepare(&trace, &device) == 0);
    assert(f.writes == 4 && (f.divider & 15) == 15);
    assert(shiba_spi20_clock_restore(&trace, &device) == 0 && f.writes == 5);

    seed();
    f.stuck_after_write = true;
    assert(shiba_spi20_clock_prepare(&trace, &device) == -ETIMEDOUT && f.writes == 1);
    f.stuck_after_write = false;
    f.power = 0;
    assert(shiba_spi20_clock_restore(&trace, &device) == -EHOSTDOWN && f.writes == 1);
    f.power = 1;
    f.divider = BIT(24) | 7;
    assert(shiba_spi20_clock_restore(&trace, &device) == -EUCLEAN && f.writes == 1);
    f.divider = BIT(24) | 15;
    assert(shiba_spi20_clock_restore(&trace, &device) == 0 && f.writes == 2);
    assert(f.divider == BIT(24));
    puts("SPI20 divide-by-16 ownership, readback, timeout, and restoration passed");
}
"""

with tempfile.TemporaryDirectory(prefix="shiba-spi20-divider-") as temp:
    program = Path(temp) / "test.c"
    binary = program.with_suffix("")
    program.write_text("\n".join((prefix, *definitions, mocks, transaction, suffix)))
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", str(program),
                    "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

driver = (root / "drivers/spi/spi-s3c64xx.c").read_text()
assert "host->prepare_message = s3c64xx_spi_prepare_message;" in driver
assert "host->unprepare_message = s3c64xx_spi_unprepare_message;" in driver
assert "shiba_spi20_clock_prepare(sdd->clock_trace, &spi->dev)" in driver
assert "shiba_spi20_clock_restore(sdd->clock_trace, &msg->spi->dev)" in driver
