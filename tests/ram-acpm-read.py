#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the awake PMIC reads and the input driver's final supply readback."""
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
assert re.findall(r'\b(regmap_\w+)\(', provider) == ['regmap_read'] * 5
assert re.findall(r'regmap_read\(test->(\w+), S2MPG14_(\w+),', provider) == [
    ('pmic', 'PMIC_L4CTRL'), ('pmic', 'PMIC_L25CTRL'),
    ('pmic', 'PMIC_L4CTRL'), ('pmic', 'PMIC_L25CTRL'), ('common', 'COMMON_CHIPID')]
assert 'test->pmic = parent->regmap_pmic;' in provider
assert 'dev_get_regmap(dev->parent, "common")' in provider
assert 'of_platform_populate' not in provider
assert 'DEVICE_ATTR_RO(shiba_ram_acpm_id)' in provider
assert 'S2MPG14_COMMON_CHIPID' in provider
assert not re.search(r'\b(?:write[bwlq]|regmap_write|regmap_update_bits)\(', provider)
code = '#define CONFIG_SHIBA_RAM_SPI_HOST 1\n#define PM_SUSPEND_ON 0\n' + irq['callbacks']
code += irq['fn'](pm, 'shiba_ram_acpm_ready')
for name in ('COMMON_CHIPID', 'PMIC_L4CTRL', 'PMIC_L25CTRL'):
    code += re.search(r'^#define S2MPG14_' + name + r'\s+\w+$', reg, re.M)[0] + '\n'
code += r"""
#include <sys/types.h>
#define noinline __attribute__((noinline))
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
#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE
#define WINDOW_NS (250 * NSEC_PER_SEC)
#elif defined(CONFIG_SHIBA_RAM_TOUCH_IRQ)
#define WINDOW_NS (52 * NSEC_PER_SEC)
#else
#define WINDOW_NS (30 * NSEC_PER_SEC)
#endif
#ifdef CONFIG_SHIBA_RAM_ACPM_MFD
struct regmap { int unused; };
static struct regmap common;
#ifdef CONFIG_SHIBA_RAM_TOUCH_RAILS
static struct regmap pmic;
static unsigned int reads, expire, fail;
#ifdef CONFIG_SHIBA_RAM_TOUCH_INPUT
static unsigned int control[2] = {0xfc, 0xec};
static bool powered = true;
static unsigned int input_checks;
static bool shiba_ram_input_ready(unsigned int step, bool on)
{
    assert(shiba_ram_acpm_ready(step));
    assert(on == (input_checks < 3));
    assert(step == (on ? input_checks : 2));
    assert(calls == step + 1 && reads == calls * 2);
    ++input_checks;
    return powered == on;
}
#else
static unsigned int control[2] = {0xd2, 0x15};
#endif
#endif
static int regmap_read(struct regmap *map, unsigned int reg, unsigned int *value)
{
#ifdef CONFIG_SHIBA_RAM_TOUCH_RAILS
    if (map == &pmic) {
        unsigned int index = reads % 2;
        assert(reg == (index ? 0x43 : 0x2e));
#ifdef CONFIG_SHIBA_RAM_TOUCH_INPUT
        if (reads >= 6)
            assert(reads < 8 && calls == 3 && input_checks == 4 && !powered);
        else
#endif
            assert(calls == reads / 2 + 1);
        assert(shiba_ram_acpm_ready(calls - 1));
        *value = control[index];
        ++reads;
        if (expire == reads + 1)
            now = WINDOW_NS;
        return fail == reads ? -ETIMEDOUT : 0;
    }
    assert(reads == calls * 2);
    if (expire == 1)
        now = WINDOW_NS;
#endif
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
#ifdef CONFIG_SHIBA_RAM_TOUCH_RAILS
    struct shiba_ram_acpm probe = { .common = &common, .pmic = &pmic };
    const char *expected = "match rails\n";
#elif defined(CONFIG_SHIBA_RAM_ACPM_MFD)
    struct shiba_ram_acpm probe = { .common = &common };
#else
    struct acpm_ops ops = { .pmic.read_reg = read_id };
    struct acpm_handle handle = { .ops = &ops };
    struct shiba_ram_acpm probe = { .handle = &handle };
#endif
#ifndef CONFIG_SHIBA_RAM_TOUCH_RAILS
    const char *expected = "match\n";
#endif
    struct device dev = { &probe };
    char text[64] = {};
    assert(argc == 2);
    pm_suspend_target_state = PM_SUSPEND_ON;
    current = &other;
    assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && !calls);
    current = &pid1;
    now = WINDOW_NS;
    assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && !calls);
    now = NSEC_PER_SEC;
    for (unsigned int i = 0; i <= 2; ++i) {
        assert(shiba_ram_acpm_ready(i));
#ifdef CONFIG_SHIBA_RAM_TOUCH_INPUT
        /* Even a stable but incorrect initial setting must be rejected. */
        if (!i && !strncmp(argv[1], "on-", 3)) {
            if (!strcmp(argv[1], "on-missing")) powered = false;
            else if (!strcmp(argv[1], "on-mode4")) control[0] ^= 0x40;
            else if (!strcmp(argv[1], "on-selector25")) control[1] ^= 1;
            else assert(0);
            assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && probe.failed);
            assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0);
            assert(!probe.step && calls == 1 && reads == 2);
            return 0;
        }
#endif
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
#ifdef CONFIG_SHIBA_RAM_TOUCH_RAILS
        if (i == 1 && strcmp(argv[1], "ok") && strncmp(argv[1], "off-", 4)) {
            unsigned int count = 4;
            if (!strcmp(argv[1], "fail4")) { fail = 3; count = 3; }
            else if (!strcmp(argv[1], "fail25")) fail = 4;
            else if (!strcmp(argv[1], "late-id")) { expire = 1; count = 2; }
            else if (!strcmp(argv[1], "late4")) { expire = 4; count = 3; }
            else if (!strcmp(argv[1], "late25")) expire = 5;
            else if (!strcmp(argv[1], "mode4")) control[0] ^= 0x40;
            else if (!strcmp(argv[1], "mode25")) control[1] ^= 0x80;
            else if (!strcmp(argv[1], "selector4")) control[0] ^= 1;
            else if (!strcmp(argv[1], "selector25")) control[1] ^= 1;
            else assert(0);
            assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0);
            assert(probe.failed && probe.step == 1 && calls == 2 && reads == count);
            now = 4 * NSEC_PER_SEC;
            assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0);
            assert(calls == 2 && reads == count);
            return 0;
        }
#endif
        assert(shiba_ram_acpm_id_show(&dev, NULL, text) == (ssize_t)strlen(expected));
        assert(calls == i + 1 && !strcmp(text, expected));
#ifdef CONFIG_SHIBA_RAM_TOUCH_RAILS
        assert(reads == calls * 2);
#endif
        if (i == 2)
            break;
        assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == i + 1);
        pm_suspend_target_state = PM_SUSPEND_TO_IDLE;
        assert(!shiba_ram_acpm_ready(i));
#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE
        bool power = i == 1;
#else
        bool power = false;
#endif
        if (power)
            now += 180 * NSEC_PER_SEC;
        assert(!ram_begin());
        if (power)
            assert(!zuma_ram_key_wake(&irq1, true));
        assert(!ram_key_prepare_late());
        assert(zuma_ram_key_wake(&irq1, true) == -EBUSY);
        assert(!s3c2410wdt_zuma_sleep(&cl0, false));
        ram_check();
        assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == i + 1);
        now += (power ? 21 : 2) * NSEC_PER_SEC;
        s2idle_state = S2IDLE_STATE_ENTER;
        if (power) {
            wakeline = irq1.irq;
            shiba_ram_key_edge(wakeline);
            assert(!zuma_ram_key_wake(&irq1, false));
        } else {
            wake_timeout(&wake_timer);
        }
        s2idle_state = 0;
        if (!strcmp(argv[1], "irq"))
            wakeline = irq1.irq;
        ram_end();
        assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == i + 1);
        pm_suspend_target_state = PM_SUSPEND_ON;
        if (wakeline && !power) {
            assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == 1);
            return 0;
        }
    }
    assert(calls == 3 && !shiba_ram_acpm_ready(3));
#ifdef CONFIG_SHIBA_RAM_TOUCH_INPUT
    /* No fourth chip ID request. A single post-unbind read consumes the
     * last awake window even if either rail or the caller check fails.
     */
    assert(input_checks == 3 && reads == 6 && probe.step == 3 && !probe.failed);
    unsigned int count = 8;
    powered = false;
    control[0] = 0x3c;
    control[1] = 0x2c;
    now = WINDOW_NS - 1;
    if (!strcmp(argv[1], "off-bound")) { powered = true; count = 6; }
    else if (!strcmp(argv[1], "off-caller")) { current = &other; count = 6; }
    else if (!strcmp(argv[1], "off-suspend")) { pm_suspend_target_state = PM_SUSPEND_TO_IDLE; count = 6; }
    else if (!strcmp(argv[1], "off-late")) { now = WINDOW_NS; count = 6; }
    else if (!strcmp(argv[1], "off-fail4")) { fail = 7; count = 7; }
    else if (!strcmp(argv[1], "off-fail25")) fail = 8;
    else if (!strcmp(argv[1], "off-late4")) { expire = 8; count = 7; }
    else if (!strcmp(argv[1], "off-late25")) expire = 9;
    else if (!strcmp(argv[1], "off-mode4")) { control[0] ^= 0x40; count = 7; }
    else if (!strcmp(argv[1], "off-mode25")) control[1] ^= 0x80;
    else if (!strcmp(argv[1], "off-selector4")) { control[0] ^= 1; count = 7; }
    else if (!strcmp(argv[1], "off-selector25")) control[1] ^= 1;
    else assert(!strcmp(argv[1], "ok"));
    text[0] = 0;
    ssize_t ret = shiba_ram_acpm_id_show(&dev, NULL, text);
    if (!strcmp(argv[1], "ok"))
        assert(ret == 4 && !strcmp(text, "off\n"));
    else
        assert(ret < 0 && !text[0]);
    assert(probe.failed && calls == 3 && reads == count);
    current = &pid1;
    now = 5 * NSEC_PER_SEC;
    pm_suspend_target_state = PM_SUSPEND_ON;
    powered = false;
    assert(shiba_ram_acpm_ready(2));
#endif
    assert(shiba_ram_acpm_id_show(&dev, NULL, text) < 0 && calls == 3);
#ifdef CONFIG_SHIBA_RAM_TOUCH_INPUT
    assert(reads == count);
#elif defined(CONFIG_SHIBA_RAM_TOUCH_RAILS)
    assert(reads == 6);
#endif
    return 0;
}
"""
mfd = '#define CONFIG_SHIBA_RAM_ACPM_MFD 1\n'
rails = mfd + '#define CONFIG_SHIBA_RAM_TOUCH_RAILS 1\n'
tap = rails + '#define CONFIG_SHIBA_RAM_TOUCH_IRQ 1\n'
cases = ['ok', 'transport', 'firmware', 'id', 'irq']
for defines in ('', mfd):
    irq['run'](defines + code, cases)
rail_faults = ['fail4', 'fail25', 'late4', 'late25', 'mode4', 'mode25', 'selector4', 'selector25']
cases += ['late-id', *rail_faults]
for defines in (rails, tap):
    irq['run'](defines + code, cases)
inputs = tap + '#define CONFIG_SHIBA_RAM_TOUCH_INPUT 1\n'
input_cases = cases + ['on-missing', 'on-mode4', 'on-selector25', 'off-bound', 'off-caller',
                       'off-suspend', 'off-late'] + ['off-' + fault for fault in rail_faults]
irq['run'](inputs + code, input_cases)
if 'CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE' in pm:
    irq['run'](inputs + '#define CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE 1\n' + code, input_cases)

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
print('Passed ID and supply read windows, terminal error checks and SMPL_WARN guards.')
