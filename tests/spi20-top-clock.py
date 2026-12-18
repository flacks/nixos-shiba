"""Check the actual TOP snapshot against the modeled clock-provider lifetime."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / "drivers/clk/samsung/clk-shiba-peric1.c").read_text()
header = (root / "include/linux/soc/samsung/shiba.h").read_text()
sections = (
    r"struct shiba_spi20_top_snapshot \{.*?\n\};",
    r"static const u32 shiba_pll_offsets\[\] = .*?;",
    r"static void shiba_read_spi20_top\(.*?\n\}",
    r"int shiba_spi20_top_sample\(.*?\n\}",
)
code = [re.search(expression, header if i == 0 else source, re.S)
        for i, expression in enumerate(sections)]
if not all(code):
    raise SystemExit("SPI20 TOP sampler is missing")
assert "platform_set_drvdata(pdev, cmu);" in source

prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
struct device_node { int unused; };
struct device_driver { int unused; };
struct device { struct device_driver *driver; };
struct shiba_peric1 { void *top; unsigned long oscillator; };
struct platform_device { struct device dev; struct shiba_peric1 *data; };
static struct { struct device_driver driver; } shiba_peric1_driver;
static struct device_driver other_driver;
static struct device_node np;
static struct platform_device provider;
static u32 registers[0x8000 / 4];
static const u32 pll_offsets[] = { 0x14c, 0x1cc, 0x20c, 0x24c };
static unsigned int parent, reads, changes_at, node_refs, dev_refs;
static bool locked, busy;
static int unavailable;

static struct device_node *of_find_node_by_path(const char *path)
{
    assert(!strcmp(path, "/clock-controller@26040000"));
    if (unavailable == 1)
        return NULL;
    node_refs++;
    return &np;
}

static void of_node_put(struct device_node *node)
{
    assert(node == &np && node_refs == 1);
    node_refs--;
}

static struct platform_device *of_find_device_by_node(struct device_node *node)
{
    assert(node == &np && node_refs == 1);
    if (unavailable == 2)
        return NULL;
    dev_refs++;
    return &provider;
}

static bool device_trylock(struct device *dev)
{
    assert(dev == &provider.dev && dev_refs == 1 && !locked);
    return locked = !busy;
}

static void device_unlock(struct device *dev)
{
    assert(dev == &provider.dev && locked);
    locked = false;
}

static void put_device(struct device *dev)
{
    assert(dev == &provider.dev && dev_refs == 1 && !locked);
    dev_refs--;
}

static struct shiba_peric1 *platform_get_drvdata(struct platform_device *pdev)
{
    assert(pdev == &provider && locked);
    return provider.data;
}

static u32 readl(const void *address)
{
    const u32 *reg = address;
    const u32 offsets[] = { 0x1098, 0x1890, 0x20c0, pll_offsets[parent], pll_offsets[parent] + 0x14 };
    assert(locked && dev_refs == 1 && reads < 10);
    assert(reg == &registers[offsets[reads % 5] / 4]);
    return *reg ^ (++reads == changes_at ? 0x80 : 0);
}
"""

suffix = r"""
int main(void)
{
    struct shiba_peric1 cmu = { .top = registers, .oscillator = 24576000 };
    struct shiba_spi20_top_snapshot snapshot = {0};
    provider.dev.driver = &shiba_peric1_driver.driver;
    provider.data = &cmu;
    registers[0x1890 / 4] = 0x7;
    registers[0x20c0 / 4] = 0x200000;

    for (parent = 0; parent < 4; parent++) {
        registers[0x1098 / 4] = parent;
        registers[pll_offsets[parent] / 4] = 0xa0820201 + parent;
        registers[(pll_offsets[parent] + 0x14) / 4] = 0x800 + parent;
        for (changes_at = 0; changes_at <= 10; changes_at++) {
            reads = 0;
            assert(shiba_spi20_top_sample(&snapshot) == (changes_at ? -EAGAIN : 0));
            assert(reads == 10 && !node_refs && !dev_refs && !locked);
            if (!changes_at) {
                assert(snapshot.mux == parent && snapshot.div == 0x7 && snapshot.gate == 0x200000);
                assert(snapshot.pll_con3 == 0xa0820201 + parent && snapshot.pll_con8 == 0x800 + parent);
                assert(snapshot.oscillator == 24576000);
            }
        }
    }

    reads = 0;
    for (unavailable = 1; unavailable <= 2; unavailable++) {
        assert(shiba_spi20_top_sample(&snapshot) == -ENODEV);
        assert(!reads && !node_refs && !dev_refs && !locked);
    }
    unavailable = 0;
    busy = true;
    assert(shiba_spi20_top_sample(&snapshot) == -EAGAIN);
    busy = false;
    provider.dev.driver = &other_driver;
    assert(shiba_spi20_top_sample(&snapshot) == -ENODEV);
    provider.dev.driver = &shiba_peric1_driver.driver;
    provider.data = NULL;
    assert(shiba_spi20_top_sample(&snapshot) == -ENODEV);
    assert(!reads && !node_refs && !dev_refs && !locked);
    puts("SPI20 TOP: 49 ownership, PLL selection and sample stability cases passed");
}
"""

with tempfile.TemporaryDirectory(prefix="shiba-spi20-top-") as directory:
    program = Path(directory) / "top.c"
    binary = program.with_suffix("")
    program.write_text(prefix + "\n".join(match.group() for match in code) + suffix)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    str(program), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
