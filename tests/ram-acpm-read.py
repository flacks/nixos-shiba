#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the fixed PMIC transaction and the three awake-only read windows."""
from pathlib import Path
import re
import runpy
import sys

here = Path(__file__).resolve().parent
kernel = Path(sys.argv[1])
irq = runpy.run_path(str(here / 'ram-power-irq.py'))
provider = (kernel / 'drivers/soc/samsung/shiba-ram-acpm.c').read_text()
pm = (kernel / 'drivers/soc/samsung/shiba-ram-s2idle.c').read_text()
reg = (kernel / 'include/linux/mfd/samsung/s2mpg14.h').read_text()
assert re.findall(r'pmic\.(\w+)\(', provider) == ['read_reg']
assert re.findall(r'\b(regmap_\w+)\(', provider) == ['regmap_read']
assert 'dev_get_regmap(dev->parent, "common")' in provider
assert 'of_platform_populate' not in provider
assert 'DEVICE_ATTR_RO(shiba_ram_acpm_id)' in provider
assert 'S2MPG14_COMMON_CHIPID' in provider
assert not re.search(r'\b(?:write[bwlq]|regmap_write|regmap_update_bits)\(', provider)
code = '#define CONFIG_SHIBA_RAM_SPI_HOST 1\n#define PM_SUSPEND_ON 0\n' + irq['callbacks']
code += irq['fn'](pm, 'shiba_ram_acpm_ready')
code += re.search(r'^#define S2MPG14_COMMON_CHIPID\s+\w+$', reg, re.M)[0] + '\n'
code += r"""
#include <sys/types.h>
typedef unsigned char u8;
struct acpm_handle;
struct pmic_ops {
    int (*read_reg)(struct acpm_handle *, unsigned int, u8, u8, u8, u8 *);
};
struct acpm_ops { struct pmic_ops pmic; };
struct acpm_handle { struct acpm_ops *ops; };
struct device { void *data; };
struct device_attribute;
#define dev_get_drvdata(dev) ((dev)->data)
#define sysfs_emit(buf, ...) snprintf(buf, 64, __VA_ARGS__)
static unsigned int calls;
static int error;
static u8 revision = 3;
#ifdef CONFIG_SHIBA_RAM_ACPM_MFD
struct regmap { int unused; };
static struct regmap common;
static int regmap_read(struct regmap *map, unsigned int reg, unsigned int *value)
{
    assert(map == &common && reg == 0x0b);
    ++calls;
    *value = revision;
    return error;
}
#else
static int read_id(struct acpm_handle *handle, unsigned int channel, u8 type,
                   u8 reg, u8 speedy, u8 *value)
{
    assert(channel == 2 && !type && reg == 0x0b && !speedy);
    ++calls;
    *value = revision;
    return error;
}
#endif
"""
code += provider[provider.index('struct shiba_ram_acpm {'):provider.index('static DEVICE_ATTR_RO')]
code += r"""
int main(int argc, char **argv)
{
#ifdef CONFIG_SHIBA_RAM_ACPM_MFD
    struct shiba_ram_acpm probe = { .common = &common };
#else
    struct acpm_ops ops = { .pmic.read_reg = read_id };
    struct acpm_handle handle = { .ops = &ops };
    struct shiba_ram_acpm probe = { .handle = &handle };
#endif
    struct device dev = { &probe };
    char text[64] = {};
    assert(argc == 2);
    pm_suspend_target_state = PM_SUSPEND_ON;
    current = &other;
    assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && !calls);
    current = &pid1;
    now = 30 * NSEC_PER_SEC;
    assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && !calls);
    now = NSEC_PER_SEC;
    for (unsigned int i = 0; i <= 2; ++i) {
        assert(shiba_ram_acpm_ready(i));
        if (i == 1) {
            if (!strcmp(argv[1], "transport"))
                error = -ETIMEDOUT;
            if (!strcmp(argv[1], "firmware"))
                error = -EIO;
            if (!strcmp(argv[1], "id"))
                revision = 4;
            if (error || revision != 3) {
                assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == 2);
                error = 0;
                revision = 3;
                assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == 2);
                return 0;
            }
        }
        assert(shiba_ram_acpm_id_show(&dev, NULL, text) == 6 && calls == i + 1);
        assert(!strcmp(text, "match\n"));
        assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == i + 1);
        if (i == 2)
            break;
        pm_suspend_target_state = PM_SUSPEND_TO_IDLE;
        assert(!shiba_ram_acpm_ready(i));
        assert(!ram_begin());
        assert(!ram_key_prepare_late());
        assert(zuma_ram_key_wake(&irq1, true) == -EBUSY);
        assert(!s3c2410wdt_zuma_sleep(&cl0, false));
        ram_check();
        assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == i + 1);
        now += 2 * NSEC_PER_SEC;
        s2idle_state = S2IDLE_STATE_ENTER;
        wake_timeout(&wake_timer);
        s2idle_state = 0;
        if (!strcmp(argv[1], "irq"))
            wakeline = irq1.irq;
        ram_end();
        assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == i + 1);
        pm_suspend_target_state = PM_SUSPEND_ON;
        if (wakeline) {
            assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == 1);
            return 0;
        }
    }
    assert(calls == 3 && !shiba_ram_acpm_ready(3));
    assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == 3);
    return 0;
}
"""
for defines in ('', '#define CONFIG_SHIBA_RAM_ACPM_MFD 1\n'):
    irq['run'](defines + code, ['ok', 'transport', 'firmware', 'id', 'irq'])

# Only suppress selection of the known, unused SMPL_WARN mux in the RAM test.
adapter = (kernel / 'drivers/i2c/busses/i2c-shiba-acpm.c').read_text()
pin = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#define __free(x)
typedef uint32_t __be32;
struct device;
struct device_node { const char *name, *value; int count; };
struct property { int length; };
struct of_changeset { int queued, fail; };
static struct property state = {4}, names = {8};
static struct device_node group = {"smpl-warn", "gpa9-4", 1};
static int extra;
#define of_parse_phandle(np, key, idx) (&group)
#define of_property_count_strings(np, key) ((np)->count)
#define of_property_match_string(np, key, text) strcmp((np)->value, text)
#define of_node_name_eq(np, text) (!strcmp((np)->name, text))
#define dev_info(...) ((void)0)
static struct property *of_find_property(struct device_node *np, const char *key, void *len)
{
    if (!strcmp(key, "pinctrl-0")) return &state;
    if (!strcmp(key, "pinctrl-names")) return &names;
    assert(!strcmp(key, "pinctrl-1"));
    return extra ? &state : NULL;
}
static int of_changeset_remove_property(struct of_changeset *cs, struct device_node *np,
                                        struct property *prop)
{
    assert(prop == (cs->queued ? &names : &state));
    return ++cs->queued == cs->fail ? -ENOMEM : 0;
}
"""
pin += irq['fn'](adapter, 'shiba_ram_skip_smpl_warn')
pin += r"""
int main(int argc, char **argv)
{
    struct device_node pmic = {"pmic", "default", 1};
    struct of_changeset cs = {};
    assert(argc == 2);
    const char *mode = argv[1];
    if (!strcmp(mode, "extra")) extra = 1;
    if (!strcmp(mode, "multi")) state.length = 8;
    if (!strcmp(mode, "state")) pmic.value = "sleep";
    if (!strcmp(mode, "group")) group.name = "other";
    if (!strcmp(mode, "pin")) group.value = "gpa9-3";
    if (!strcmp(mode, "two")) group.count = 2;
    if (!strcmp(mode, "first")) cs.fail = 1;
    if (!strcmp(mode, "second")) cs.fail = 2;
    int ret = shiba_ram_skip_smpl_warn(NULL, &cs, &pmic);
    if (!strcmp(mode, "ok")) assert(!ret && cs.queued == 2);
    else if (cs.fail) assert(ret == -ENOMEM && cs.queued == cs.fail);
    else assert(ret == -EINVAL && !cs.queued);
    return 0;
}
"""
irq['run'](pin, ['ok', 'extra', 'multi', 'state', 'group', 'pin', 'two', 'first', 'second'])
print('Passed direct and MFD ID read windows, terminal error checks and SMPL_WARN guards.')
