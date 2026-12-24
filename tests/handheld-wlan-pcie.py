# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the WLAN snapshot against synthetic platform and PMU resources."""
from pathlib import Path
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
source = (kernel / "drivers/soc/samsung/shiba-wlan-pcie-snapshot.c").read_text()
body = source[source.index("#define ZUMA_PCIE_PHY_BYPASS"):source.index("static const struct file_operations shiba_wlan_clocks_fops;")]
model = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <linux/soc/samsung/exynos-regs-pmu.h>
#define __init
#define __initconst
#define __free(t)
#define guard(t) (void)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(a[0]))
#define BIT(n) (1U << (n))
#define IORESOURCE_MEM 0x200
#define IS_ERR(x) ((x) == NULL)
#define PTR_ERR(x) (-EAGAIN)
#define pr_info(fmt, state) (reported = (state))
typedef uint32_t u32;
typedef uint64_t resource_size_t;
struct device_node { const char *compatible; };
struct device { struct device_node *of_node; bool driver; };
struct platform_device { struct device dev; };
struct resource { resource_size_t start, size; };
struct of_pci_range_parser { int count; };
struct of_pci_range { uint64_t cpu_addr, pci_addr, size; int flags; };
struct regmap { unsigned int bits; };
static struct device_node rc = {"samsung,exynos-pcie-rc"}, child = {"android,bcmdhd_wlan"};
static struct device_node pmu = {"google,zuma-pmu"};
static struct platform_device port = {{&rc, false}};
static struct regmap regs;
static const char *reported;
static int reads, fault;

static struct device_node *of_get_child_by_name(struct device_node *n, const char *name) {
    assert(n == &rc && !strcmp(name, "wlan"));
    return fault == 1 ? NULL : &child;
}
static struct device_node *of_parse_phandle(struct device_node *n, const char *name, int i) {
    assert(n == &rc && !strcmp(name, "samsung,syscon-phandle") && !i);
    return fault == 2 ? NULL : &pmu;
}
static bool of_device_is_available(struct device_node *n) {
    return !(n == &child && fault == 3);
}
static bool of_device_is_compatible(struct device_node *n, const char *want) {
    return !strcmp(n->compatible, want) && !(n == &pmu && fault == 4);
}
static bool of_node_is_type(struct device_node *n, const char *type) {
    return n == &rc && !strcmp(type, "pci");
}
static int of_property_count_u32_elems(struct device_node *n, const char *key) {
    if (!strcmp(key, "ranges")) return fault == 5 ? 8 : 7;
    return n == &rc && fault == 6 ? 2 : 1;
}
static int of_property_read_u32(struct device_node *n, const char *key, u32 *v) {
    if (!strcmp(key, "ch-num")) *v = !(fault == (n == &rc ? 7 : 8));
    else if (!strcmp(key, "ip-ver")) *v = 0x986500;
    else if (!strcmp(key, "num-lanes")) *v = 1;
    else if (!strcmp(key, "max-link-speed")) *v = 3;
    else if (!strcmp(key, "pmu-offset")) *v = fault == 9 ? 0 : 0x3ec8;
    else return -EINVAL;
    return 0;
}
static struct resource *platform_get_resource_byname(struct platform_device *p, int type,
                                                      const char *name) {
    static struct resource windows[] = {{0x13120000,0x2000}, {0x13140000,0x5000},
        {0x13160000,0x3000}, {0x13400000,0x381000}, {0x60ffe000,0x2000}};
    static const char *names[] = {"elbi", "pcs", "phy", "dbi", "config"};
    assert(p == &port && type == IORESOURCE_MEM);
    for (unsigned int i = 0; i < ARRAY_SIZE(windows); i++)
        if (!strcmp(name, names[i])) return fault == 10 + (int)i ? NULL : &windows[i];
    return NULL;
}
#define resource_size(r) ((r)->size)
static int of_pci_range_parser_init(struct of_pci_range_parser *p, struct device_node *n) {
    assert(n == &rc);
    p->count = fault == 15 ? 2 : 1;
    return 0;
}
#define of_range_count(p) ((p)->count)
static bool of_pci_range_parser_one(struct of_pci_range_parser *p, struct of_pci_range *m) {
    assert(p->count == 1);
    *m = (struct of_pci_range){0x60000000, 0x60000000, 0xff0000, IORESOURCE_MEM};
    if (fault == 16) m->pci_addr++;
    if (fault == 17) m->size = 0x1000000;
    if (fault == 18) m->flags = 0;
    return true;
}
static int of_address_to_resource(struct device_node *n, int i, struct resource *r) {
    assert(n == &pmu && !i);
    *r = (struct resource){0x15460000, 0x10000};
    if (fault == 19) r->start++;
    return 0;
}
static struct regmap *exynos_get_pmu_regmap_by_phandle(struct device_node *n, const char *key) {
    assert(n == &pmu && key == NULL);
    return fault == 20 ? NULL : &regs;
}
static int regmap_read(struct regmap *m, unsigned int off, unsigned int *v) {
    assert(m == &regs && off == 0x3ec8 && !reads);
    reads++;
    *v = m->bits;
    return fault == 21 ? -EIO : 0;
}
"""
main = r"""
int main(void) {
    port.dev.driver = true;
    assert(shiba_wlan_snapshot(&port) == -EBUSY && !reads);
    port.dev.driver = false;
    for (fault = 1; fault <= 20; fault++)
        assert(shiba_wlan_snapshot(&port) < 0 && !reads && !reported);
    assert(shiba_wlan_snapshot(&port) == -EIO && reads == 1 && !reported);
    fault = 0;
    for (regs.bits = 0x400; regs.bits <= 0x401; regs.bits++) {
        reads = 0;
        assert(!shiba_wlan_snapshot(&port) && reads == 1);
        assert(!strcmp(reported, regs.bits & 1 ? "bypassed" : "enabled"));
    }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "test"
    flags = ["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-idirafter", kernel / "include",
             "-x", "c", "-", "-o", exe]
    subprocess.run(flags, input=model + body + main, text=True, check=True)
    subprocess.run([exe], check=True)
print("WLAN PCIe snapshot passed ownership, 20 input failures, read error and both PHY states.")

# Compile both variants of the driver's real permission tables. Exercise the
# normal regmap path and the separate accelerated update callback on the host.
pmu = (kernel / "drivers/soc/samsung/gs101-pmu.c").read_text()
pmu = pmu[pmu.index("#define ZUMA_CLUSTER0_NONCPU_OUT"):pmu.index("const struct exynos_pmu_data zuma_pmu_data")]
regmap = (kernel / "drivers/base/regmap/regmap.c").read_text()
regmap = regmap[regmap.index("bool regmap_reg_in_ranges("):regmap.index("EXPORT_SYMBOL_GPL(regmap_check_range_table)")]
policy = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <linux/soc/samsung/exynos-regs-pmu.h>
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(a[0]))
#define EXPORT_SYMBOL_GPL(name)
#define regmap_reg_range(a, b) {a, b}
#define regmap_reg_in_range(reg, r) ((reg) >= (r)->min && (reg) <= (r)->max)
struct regmap;
struct regmap_range { unsigned int min, max; };
struct regmap_access_table {
    const struct regmap_range *yes_ranges, *no_ranges;
    unsigned int n_yes_ranges, n_no_ranges;
};
static int tensor_sec_update_bits(void *ctx, unsigned int reg, unsigned int mask, unsigned int val)
{
    return 0;
}
#ifdef CONFIG_SHIBA_WLAN_PHY_TEST
static int calls;
static int tensor_sec_reg_rmw(void *ctx, unsigned int reg, unsigned int mask, unsigned int val)
{
    assert(reg == 0x3ec8);
#ifdef CONFIG_SHIBA_WLAN_RETAIN_TEST
    if (mask == BIT(10)) assert(val == mask);
    else
#endif
        assert(mask == 1 && val <= 1);
    calls++;
    return -EIO;
}
#endif
"""
checks = r"""
int main(void) {
    const unsigned int target = 0x3ec8;
    assert(ZUMA_PHY_CTRL_PCIE_GEN3A_1 == target);
    assert(regmap_check_range_table(NULL, target, &zuma_pmu_rd_table) == EXPECT_READ);
    assert(!regmap_check_range_table(NULL, target, &zuma_pmu_wr_table));
    for (unsigned int i = 0; i < 32; i++) {
        unsigned int bit = 1U << i;
        if (i) {
            int result = -EACCES;
#ifdef CONFIG_SHIBA_WLAN_RETAIN_TEST
            if (i == 10) result = -EIO;
#endif
            assert(zuma_pmu_update_bits(NULL, target, bit, 0) == -EACCES);
            assert(zuma_pmu_update_bits(NULL, target, bit | 1, bit | 1) == -EACCES);
            assert(zuma_pmu_update_bits(NULL, target, BIT(10), bit | 1) == -EACCES);
            assert(zuma_pmu_update_bits(NULL, target, 1, bit) == -EACCES);
            assert(zuma_pmu_update_bits(NULL, target, bit, bit) == result);
        }
        assert(zuma_pmu_update_bits(NULL, target + 4, bit, bit) == -EACCES);
    }
    assert(zuma_pmu_update_bits(NULL, target, 0, 0) == -EACCES);
    assert(zuma_pmu_update_bits(NULL, target, ~0U, 0) == -EACCES);
#ifdef CONFIG_SHIBA_WLAN_PHY_TEST
    assert(zuma_pmu_update_bits(NULL, target, 1, 1) == -EIO);
    assert(zuma_pmu_update_bits(NULL, target, 1, 0) == -EIO);
#ifdef CONFIG_SHIBA_WLAN_RETAIN_TEST
    assert(calls == 3);
#else
    assert(calls == 2);
#endif
#else
    assert(zuma_pmu_update_bits(NULL, target, 1, 1) == -EACCES);
    assert(zuma_pmu_update_bits(NULL, target, 1, 0) == -EACCES);
#endif
    assert(!regmap_check_range_table(NULL, target - 4, &zuma_pmu_rd_table));
    assert(!regmap_check_range_table(NULL, target + 4, &zuma_pmu_rd_table));
    assert(regmap_check_range_table(NULL, ZUMA_PHY_CTRL_UFS, &zuma_pmu_wr_table));
    assert(zuma_pmu_update_bits(NULL, ZUMA_PHY_CTRL_UFS, 1, 1) == 0);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "policy"
    for enabled, phy, retain in ((0, False, False), (1, False, False),
                                 (1, True, False), (1, True, True)):
        flags = ["cc", "-Wall", "-Werror", "-O2", "-idirafter", kernel / "include",
                 f"-DEXPECT_READ={enabled}"]
        if enabled:
            flags.append("-DCONFIG_SHIBA_WLAN_PCIE_SNAPSHOT")
        if phy:
            flags.append("-DCONFIG_SHIBA_WLAN_PHY_TEST")
        if retain:
            flags.append("-DCONFIG_SHIBA_WLAN_RETAIN_TEST")
        subprocess.run([*flags, "-x", "c", "-", "-o", exe],
                       input=policy + regmap + pmu + checks, text=True, check=True)
        subprocess.run([exe], check=True)
print("Four Zuma policies refused full writes. Only the retention test can set channel 1 bit 10.")
