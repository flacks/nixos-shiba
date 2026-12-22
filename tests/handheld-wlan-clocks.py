# SPDX-License-Identifier: GPL-2.0-only
"""Run the development WLAN clock and ELBI captures against fake PM and MMIO."""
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
assert 'debugfs_create_file("shiba-wlan-elbi", 0400,' in source
assert "writel" not in helper + source

types = r"""
#include <assert.h>
#include <stdbool.h>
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
struct device_node { int dummy; } node;
struct device { struct driver *driver; int locked; struct device_node *of_node; } ufs;
struct platform_device { struct device dev; } pci = { .dev.of_node = &node };
#define to_platform_device(d) ((struct platform_device *)(d))
#define ZUMA_PCIE_PHY_BYPASS BIT(0)
#define IORESOURCE_MEM 0x200
struct resource { unsigned start, size; } elbi = {0x13120000, 0x2000};
#define resource_size(r) ((r)->size)
enum fault {
    NORMAL, CLAIM, MAP, TOP_ERR, TOP_BUSY, LOCAL_BUSY, TOP_DIFF, LOCAL_DIFF,
    PORT_CLOCK, PHY_CLOCK, HANDLES, DOMAIN, BAD_PMU, BYPASS, NO_ELBI,
    ELBI_CLAIM, ELBI_MAP, LIVE, BAD_SEL, BAD_SOFT, RESET_DIFF, PMU_DIFF, CLOCK_DIFF,
};
static enum fault fault;
static int active, refs, claimed, mapped, passes, reads, checks, reserved, attached, controls;
static unsigned char mem[0x4000], regs[0x2000];
static int changed = -1;
static bool shiba_cell(struct device_node *np, const char *key, u32 want)
{
    assert(np == &node && !want);
    if (!strcmp(key, "pcie-clk-num")) return fault != PORT_CLOCK;
    assert(!strcmp(key, "phy-clk-num"));
    return fault != PHY_CLOCK;
}
static bool of_property_present(struct device_node *np, const char *key)
{
    assert(np == &node);
    if (!strcmp(key, "clocks")) return fault == HANDLES;
    assert(!strcmp(key, "power-domains"));
    return fault == DOMAIN;
}
static int shiba_wlan_check(struct platform_device *p, unsigned *val)
{
    assert(p == &pci && pci.dev.locked && ufs.locked && refs && !reserved && !attached);
    assert(mapped && claimed && reads == 36);
    checks++;
    *val = fault == BYPASS || (fault == PMU_DIFF && checks == 2);
    return fault == BAD_PMU ? -EIO : 0;
}
static struct resource *platform_get_resource_byname(struct platform_device *p, int type,
                                                      const char *name)
{
    assert(p == &pci && type == IORESOURCE_MEM && !strcmp(name, "elbi"));
    assert(checks == 1);
    return fault == NO_ELBI ? NULL : &elbi;
}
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
    assert(pci.dev.locked && ufs.locked && d == &ufs && !refs);
    assert(!pci.dev.driver && ufs.driver == &host);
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
    if (base == elbi.start) {
        assert(mapped && claimed && refs && !reserved && checks == 1);
        assert(len == sizeof(regs) && !strcmp(name, "shiba-wlan-elbi"));
        return reserved = fault != ELBI_CLAIM;
    }
    assert(base == 0x13000000 && len == sizeof(mem) && !claimed && refs);
    assert(!strcmp(name, "shiba-wlan-clocks"));
    return claimed = fault != CLAIM;
}
static void *ioremap(unsigned base, unsigned len)
{
    if (base == elbi.start) {
        assert(mapped && reserved && !attached && len == sizeof(regs));
        attached = fault != ELBI_MAP;
        return attached ? regs : NULL;
    }
    assert(base == 0x13000000 && len == sizeof(mem) && claimed && !mapped);
    mapped = fault != MAP;
    return mapped ? mem : NULL;
}
static void iounmap(void *base)
{
    if (base == regs) {
        assert(attached && reserved && mapped);
        attached = 0;
        return;
    }
    assert(mapped && base == mem && claimed);
    mapped = 0;
}
static void release_mem_region(unsigned base, unsigned len)
{
    if (base == elbi.start) {
        assert(reserved && !attached && len == sizeof(regs));
        reserved = 0;
        return;
    }
    assert(base == 0x13000000 && len == sizeof(mem) && claimed && !mapped);
    claimed = 0;
}
static int shiba_wlan_top_sample(struct shiba_wlan_top *s)
{
    assert(mapped && claimed && refs && !reserved && passes < 3);
    passes++;
    *s = (struct shiba_wlan_top) {
        .noc_mux = changed == 0,
        .noc_div = fault == TOP_BUSY ? BIT(16) : (changed != 1),
        .noc_gate = changed == 2 ? 0 : BIT(21),
        .pcie_mux = changed == 3,
        .pcie_div = changed == 4,
        .pcie_gate = fault == TOP_DIFF ? (unsigned)passes : (changed == 5 ? 0 : BIT(21)),
    };
    return fault == TOP_ERR ? -ENODEV : 0;
}
static u32 readl(void *p)
{
    if (attached) {
        const unsigned local[3] = {0x54, 0x3a0, 0x3a4};
        assert(checks == 1 && controls < 6 && reserved && mapped && refs);
        assert(p == regs + local[controls % 3]);
        controls++;
        if (controls % 3 == 1) return fault == LIVE;
        if (controls % 3 == 2) return fault == BAD_SEL ? ~0U : 2;
        if (fault == BAD_SOFT) return ~0U;
        return fault == RESET_DIFF && controls == 6 ? 13 : 15;
    }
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
    u32 value = offset < 0x1800 ? 0x10 : offset == 0x1800 ? 1 : offset < 0x3000 ? BIT(21) : 2;
    return value ^ (changed == 6 + (reads - 1) % 18 || (fault == LOCAL_DIFF && reads == 36)
                    || (fault == CLOCK_DIFF && reads == 54));
}
"""
cases = r"""
static void test(enum fault mode, int error, int expected)
{
    int plock = pci.dev.locked, ulock = ufs.locked;
    struct shiba_wlan_clocks s;
    fault = mode;
    passes = reads = 0;
    assert(shiba_wlan_capture(&pci.dev, &ufs, &s, NULL) == error);
    assert(!checks && !reserved && !attached && !controls);
    assert(pci.dev.locked == plock && ufs.locked == ulock);
    assert(!refs && !mapped && !claimed && reads == expected);
    if (!error)
        assert(s.top.noc_div == 1 && s.local[17] == 2);
}
static void test_elbi(enum fault mode, int error, int expected)
{
    struct shiba_wlan_clocks s;
    struct shiba_wlan_elbi result;
    fault = mode;
    checks = controls = reads = passes = 0;
    assert(shiba_wlan_capture(&pci.dev, &ufs, &s, &result) == error);
    assert(!refs && !mapped && !claimed && !reserved && !attached);
    assert(!pci.dev.locked && !ufs.locked && controls == expected);
    if (changed >= 0) assert(!checks);
    if (!error) {
        assert(checks == 2 && passes == 3 && reads == 54);
        assert(!result.ltssm_enable && result.linkdown_reset == 2 && result.soft_reset == 15);
    }
}
int main(void)
{
    active = 1;
    test(NORMAL, -EBUSY, 0);
    ufs.driver = &other;
    test(NORMAL, -EBUSY, 0);
    ufs.driver = &host;
    pci.dev.driver = &other;
    test(NORMAL, -EBUSY, 0);
    pci.dev.driver = NULL;
    pci.dev.locked = 1;
    test(NORMAL, -EBUSY, 0);
    pci.dev.locked = 0;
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
    active = 0;
    test_elbi(NORMAL, -EAGAIN, 0);
    active = 1;
    for (changed = 0; changed < 24; changed++) test_elbi(NORMAL, -EAGAIN, 0);
    changed = -1;
    test_elbi(PORT_CLOCK, -ENODEV, 0);
    test_elbi(PHY_CLOCK, -ENODEV, 0);
    test_elbi(HANDLES, -ENODEV, 0);
    test_elbi(DOMAIN, -ENODEV, 0);
    test_elbi(BAD_PMU, -EIO, 0);
    test_elbi(BYPASS, -EBUSY, 0);
    test_elbi(NO_ELBI, -ENODEV, 0);
    test_elbi(ELBI_CLAIM, -EBUSY, 0);
    test_elbi(ELBI_MAP, -ENOMEM, 0);
    test_elbi(LIVE, -EBUSY, 1);
    test_elbi(BAD_SEL, -EIO, 2);
    test_elbi(BAD_SOFT, -EIO, 3);
    test_elbi(RESET_DIFF, -EAGAIN, 6);
    test_elbi(PMU_DIFF, -EAGAIN, 6);
    test_elbi(CLOCK_DIFF, -EAGAIN, 6);
    test_elbi(NORMAL, 0, 6);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "clocks"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-x", "c", "-", "-o", exe],
                   input=types + top + model + body + cases, text=True, check=True)
    subprocess.run([exe], check=True)
print("WLAN clock and ELBI reads passed ownership, PM, 24 clock changes, isolation and stability tests.")
