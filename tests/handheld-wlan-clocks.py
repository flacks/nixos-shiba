# SPDX-License-Identifier: GPL-2.0-only
"""Run the development WLAN clock capture against fake PM and MMIO."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
source = (kernel / "drivers/soc/samsung/shiba-wlan-pcie-snapshot.c").read_text()
body = source[source.index("#define SHIBA_CMU_HSI2"):source.index("static struct device *shiba_wlan_device")]
header = (kernel / "include/linux/soc/samsung/shiba.h").read_text()
top = header[header.index("struct shiba_wlan_top {"):header.index("int shiba_wlan_top_sample")]
clock = (kernel / "drivers/clk/samsung/clk-shiba-peric1.c").read_text()
helper = clock.split("int shiba_wlan_top_sample(", 1)[1].split("\n}", 1)[0]
assert re.findall(r"readl\(cmu->top \+ (0x[0-9a-f]+)\)", helper) == [
    "0x10b0", "0x18a8", "0x20d8", "0x10b4", "0x18ac", "0x20dc"]
assert 'debugfs_create_file("shiba-wlan-clocks", 0400,' in source
assert "writel" not in helper + source

types = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#define __iomem
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
typedef uint16_t u16;
typedef uint32_t u32;
"""
model = r"""
struct driver { const char *name; } host = {"exynos-ufshc"}, other = {"other"};
struct device { struct driver *driver; int locked; } port, ufs;
enum fault { NORMAL, CLAIM, MAP, TOP_ERR, TOP_BUSY, LOCAL_BUSY, TOP_DIFF, LOCAL_DIFF };
static enum fault fault;
static int active, refs, claimed, mapped, passes, reads;
static unsigned char mem[0x4000];
static int device_trylock(struct device *d)
{
    if (d->locked)
        return 0;
    d->locked = 1;
    return 1;
}
static void device_unlock(struct device *d)
{
    assert(d->locked == 1 && !refs && !claimed && !mapped);
    d->locked = 0;
}
static int pm_runtime_get_if_active(struct device *d)
{
    assert(port.locked && ufs.locked && d == &ufs && !refs);
    assert(!port.driver && ufs.driver == &host);
    refs = active > 0;
    return active;
}
static void pm_runtime_put_noidle(struct device *d)
{
    assert(d == &ufs && refs == 1 && !mapped && !claimed);
    refs--;
}
static int request_mem_region(unsigned base, unsigned len, const char *name)
{
    assert(base == 0x13000000 && len == sizeof(mem) && !claimed && refs);
    assert(!strcmp(name, "shiba-wlan-clocks"));
    return claimed = fault != CLAIM;
}
static void *ioremap(unsigned base, unsigned len)
{
    assert(base == 0x13000000 && len == sizeof(mem) && claimed && !mapped);
    mapped = fault != MAP;
    return mapped ? mem : NULL;
}
static void iounmap(void *base)
{
    assert(mapped && base == mem && claimed);
    mapped = 0;
}
static void release_mem_region(unsigned base, unsigned len)
{
    assert(base == 0x13000000 && len == sizeof(mem) && claimed && !mapped);
    claimed = 0;
}
static int shiba_wlan_top_sample(struct shiba_wlan_top *s)
{
    assert(mapped && claimed && refs && passes < 2);
    passes++;
    *s = (struct shiba_wlan_top) {
        .noc_div = fault == TOP_BUSY ? BIT(16) : 2,
        .pcie_gate = fault == TOP_DIFF ? passes : 1,
    };
    return fault == TOP_ERR ? -ENODEV : 0;
}
static u32 readl(void *p)
{
    const unsigned offsets[18] = {
        0x610, 0x620, 0x1800, 0x201c, 0x2020, 0x2088, 0x208c, 0x2090,
        0x2094, 0x209c, 0x20d4, 0x20d8, 0x20dc, 0x3000, 0x3058,
        0x3060, 0x306c, 0x3070,
    };
    unsigned offset = offsets[reads % 18];
    assert(mapped && refs && reads / 18 + 1 == passes && p == mem + offset);
    reads++;
    if (fault == LOCAL_BUSY && offset == 0x620)
        return BIT(16);
    return offset + (fault == LOCAL_DIFF && reads == 36);
}
"""
cases = r"""
static void test(enum fault mode, int error, int expected)
{
    int plock = port.locked, ulock = ufs.locked;
    struct shiba_wlan_clocks s;
    fault = mode;
    passes = reads = 0;
    assert(shiba_wlan_clock_capture(&port, &ufs, &s) == error);
    assert(port.locked == plock && ufs.locked == ulock);
    assert(!refs && !mapped && !claimed && reads == expected);
    if (!error)
        assert(s.top.noc_div == 2 && s.local[17] == 0x3070);
}
int main(void)
{
    active = 1;
    test(NORMAL, -EBUSY, 0);
    ufs.driver = &other;
    test(NORMAL, -EBUSY, 0);
    ufs.driver = &host;
    port.driver = &other;
    test(NORMAL, -EBUSY, 0);
    port.driver = NULL;
    port.locked = 1;
    test(NORMAL, -EBUSY, 0);
    port.locked = 0;
    ufs.locked = 1;
    test(NORMAL, -EBUSY, 0);
    ufs.locked = 0;
    active = 0;
    test(NORMAL, -EAGAIN, 0);
    active = -EINVAL;
    test(NORMAL, -EINVAL, 0);
    active = 1;
    test(CLAIM, -EBUSY, 0);
    test(MAP, -ENOMEM, 0);
    test(TOP_ERR, -ENODEV, 0);
    test(TOP_BUSY, -EAGAIN, 0);
    test(LOCAL_BUSY, -EAGAIN, 18);
    test(TOP_DIFF, -EAGAIN, 36);
    test(LOCAL_DIFF, -EAGAIN, 36);
    test(NORMAL, 0, 36);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "clocks"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-x", "c", "-", "-o", exe],
                   input=types + top + model + body + cases, text=True, check=True)
    subprocess.run([exe], check=True)
print("WLAN clock capture passed ownership, PM, mapping, fixed offsets and both stability checks.")
