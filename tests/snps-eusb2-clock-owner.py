#!/usr/bin/env python3
"""Run the actual SNPS probe and reference-clock helpers under UBSan."""
from pathlib import Path
import json
import os
import re
import subprocess
import sys
import tempfile

source = Path(sys.argv[1]) / 'drivers/phy/phy-snps-eusb2.c'
text = source.read_text()


def function(name):
    match = re.search(r'^static int ' + name + r'\(', text, re.M)
    assert match, name
    start = text.index('{', match.start())
    depth = 1
    end = start + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[match.start():end]


defines = []
continuation = False
for line in text.splitlines():
    if continuation or line.startswith('#define '):
        defines.append(line)
        continuation = line.endswith('\\')
state = text[text.index('static const char * const eusb2_hsphy_vreg_names'):text.index('static int snps_eusb2_hsphy_set_mode')]
tables = text[text.index('struct snps_eusb2_ref_clk {'):text.index('static int exynos_eusb2_ref_clk_init')]
tables += text[text.index('static const struct snps_eusb2_ref_clk qcom_eusb2_ref_clk'):text.index('static int qcom_eusb2_ref_clk_init')]

prelude = r'''
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t u32;
#define __iomem
#define GFP_KERNEL 0
#define ARRAY_SIZE(x) ((int)(sizeof(x) / sizeof((x)[0])))
#define BIT(n) (1UL << (n))
#define GENMASK(h, l) ((UINT32_MAX >> (31 - (h))) & (UINT32_MAX << (l)))
#define FIELD_PREP(mask, value) (((u32)(value) << __builtin_ctz(mask)) & (mask))
#define ERR_PTR(err) ((void *)(intptr_t)(err))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)
#define IS_ERR_OR_NULL(ptr) (!(ptr) || IS_ERR(ptr))
#define PTR_ERR(ptr) ((int)(intptr_t)(ptr))
struct device_node { int unused; };
struct device { unsigned magic; struct device_node *of_node; void *drvdata; };
struct phy { struct device dev; void *drvdata; };
struct platform_device { struct device dev; };
struct clk { unsigned long rate; };
struct clk_bulk_data { const char *id; struct clk *clk; };
struct reset_control { int unused; };
struct regulator_bulk_data { const char *supply; };
struct phy_provider { int unused; };
enum phy_mode { PHY_MODE_INVALID };
'''

boundary = r'''
static struct phy created;
static struct phy_provider provider;
static struct clk reference;
static unsigned writes, errors;
static unsigned long logged_rate;
static bool create_error;
static struct snps_eusb2_hsphy *allocated;
static struct clk_bulk_data *allocated_clks;
static const int snps_eusb2_hsphy_ops;
static const char * const names[] = { "ref", "bus", "ctrl" };
static const struct snps_eusb2_phy_drvdata data = {
    .clk_names = names, .num_clks = ARRAY_SIZE(names),
};
static unsigned long clk_get_rate(struct clk *clk) { return clk->rate; }
static void snps_eusb2_hsphy_write_mask(void *base, u32 reg, u32 mask, u32 value)
{ (void)base; (void)reg; (void)mask; (void)value; writes++; }
static void dev_err(struct device *dev, const char *format, ...)
{
    va_list args;
    /* A stale/NULL PHY cannot masquerade as the actual logging device. */
    assert(dev->magic == 0x504859);
    if (!strcmp(format, "unsupported ref_clk_freq: %lu\n")) {
        assert(dev == &created.dev);
        va_start(args, format); logged_rate = va_arg(args, unsigned long); va_end(args);
    }
    errors++;
}
static int dev_err_probe(struct device *dev, int error, const char *format, ...)
{ (void)dev; (void)format; return error; }
static void *devm_kzalloc(struct device *dev, size_t size, int flags)
{ (void)dev; (void)flags; return allocated = calloc(1, size); }
static const void *device_get_match_data(struct device *dev)
{ (void)dev; return &data; }
static void *devm_platform_ioremap_resource(struct platform_device *pdev, int index)
{ (void)pdev; assert(index == 0); return &writes; }
static struct reset_control *devm_reset_control_get_optional_exclusive(struct device *dev, const char *name)
{ (void)dev; (void)name; return NULL; }
static void *devm_kcalloc(struct device *dev, size_t count, size_t size, int flags)
{ (void)dev; (void)flags; return allocated_clks = calloc(count, size); }
static int devm_clk_bulk_get(struct device *dev, int count, struct clk_bulk_data *clks)
{
    (void)dev;
    for (int i = 0; i < count; i++) clks[i].clk = &reference;
    return 0;
}
static int devm_regulator_bulk_get(struct device *dev, int count, struct regulator_bulk_data *vregs)
{ (void)dev; assert(count == 2); (void)vregs; return 0; }
static struct phy *devm_of_phy_optional_get(struct device *dev, struct device_node *node, const char *name)
{ (void)dev; (void)node; (void)name; return NULL; }
static struct phy *devm_phy_create(struct device *dev, struct device_node *node, const void *ops)
{ (void)dev; (void)node; (void)ops; return create_error ? ERR_PTR(-ENOMEM) : &created; }
static void dev_set_drvdata(struct device *dev, void *value) { dev->drvdata = value; }
static void phy_set_drvdata(struct phy *phy, void *value) { phy->drvdata = value; }
static const void *of_phy_simple_xlate;
static struct phy_provider *devm_of_phy_provider_register(struct device *dev, const void *xlate)
{ (void)dev; (void)xlate; return &provider; }
'''

main = r'''
int main(int argc, char **argv)
{
    struct platform_device pdev = { .dev.magic = 0x504859 };
    bool qcom;
    int ret;

    assert(argc == 3);
    created.dev.magic = 0x504859;
    reference.rate = strtoul(argv[2], NULL, 10);
    create_error = !strcmp(argv[1], "create-error");
    ret = snps_eusb2_hsphy_probe(&pdev);
    assert(allocated);
    if (create_error) {
        assert(ret == -ENOMEM && !pdev.dev.drvdata && !created.drvdata);
        assert(!allocated->phy && !writes);
        goto done;
    }
    assert(!ret && pdev.dev.drvdata == allocated && created.drvdata == allocated);
    if (!strcmp(argv[1], "owner")) {
        assert(allocated->phy == &created);
        goto done;
    }
    qcom = !strncmp(argv[1], "qcom", 4);
    ret = qcom ? qcom_eusb2_ref_clk_init(allocated) : exynos_eusb2_ref_clk_init(allocated);
    if (strstr(argv[1], "unsupported")) {
        assert(ret == -EINVAL && errors == 1 && logged_rate == reference.rate);
        assert(!writes);
    } else {
        assert(!ret && !errors && writes == (qcom ? 4U : 3U));
    }
done:
    free(allocated_clks);
    free(allocated);
    return 0;
}
'''

cases = [('owner', 0), ('create-error', 0)]
for family in ('exynos', 'qcom'):
    cases += [(family + '-unsupported', rate) for rate in (0, 1, 19200001, 24576000, 2**64 - 1)]
cases += [('exynos-supported', rate) for rate in (19200000, 20000000, 24000000, 26000000, 48000000)]
cases += [('qcom-supported', rate) for rate in (19200000, 38400000)]
body = '\n'.join([prelude, '\n'.join(defines), state, tables, boundary,
                  function('exynos_eusb2_ref_clk_init'),
                  function('qcom_eusb2_ref_clk_init'),
                  function('snps_eusb2_hsphy_probe'), main])
failures = []
with tempfile.TemporaryDirectory(prefix='snps-clock-owner-') as folder:
    c = Path(folder) / 'actual-driver.c'
    binary = Path(folder) / 'actual-driver'
    c.write_text(body)
    subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    for mode, rate in cases:
        result = subprocess.run([str(binary), mode, str(rate)], capture_output=True, text=True)
        if result.returncode:
            failures.append(dict(mode=mode, rate=rate, exit=result.returncode,
                                 diagnostic=result.stderr[:1200]))
print(json.dumps(dict(cases=len(cases), passed=len(cases)-len(failures), failures=failures)))
raise SystemExit(bool(failures))
