#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the Shiba rail meter's C state machine against a fake ACPM channel."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile

MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

typedef uint64_t u64;
typedef uint32_t u32;
typedef uint8_t u8;
typedef int64_t ktime_t;

#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((BIT((h) + 1) - 1) & ~(BIT(l) - 1))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define DEFINE_MUTEX(name) int name
#define guard(t) (void)
static void ignore_log(const char *format, ...) { (void)format; }
#define pr_err ignore_log
#define pr_warn ignore_log
static ktime_t now;
#define ktime_get_boottime() now
#define ktime_us_delta(t1, t0) ((t1) - (t0))
#define usleep_range(min, max) (now += (min))
#define msleep(n) (now += (n) * 1000)

static u32 get_unaligned_le24(u8 *p)
{
    return p[0] | p[1] << 8 | p[2] << 16;
}

static u32 get_unaligned_le32(u8 *p)
{
    return get_unaligned_le24(p) | (u32)p[3] << 24;
}

struct acpm_handle;
struct ops {
    struct {
        int (*bulk_read)(struct acpm_handle *, int, u8, u8, u8, u8, u8 *);
        int (*update_reg)(struct acpm_handle *, int, u8, u8, u8, u8, u8);
    } pmic;
};
struct acpm_handle { struct ops *ops; };
#include "meter.h"
#ifdef LEGACY_GPU_METER
#define shiba_rail_sample shiba_gpu_sample
#define shiba_rail_meter_start shiba_gpu_meter_start
#define shiba_rail_meter_stop shiba_gpu_meter_stop
#endif

static const u8 bare_idle[256] = {
    [8] = 0x0c, 0x3b, [0x0b] = 0xff, 0x0f, 0xff, 0x0f,
};
#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
/* S2MPG14 channels 0, 3, 4 and 9 measure MIF, CPUCL0, INT and CPUCL0_M. */
#define SPEEDY 0
static const u8 android_idle[256] = {
    [8] = 0x10, 0x3a, 0, 0, 0, 0xff, 0x0f, 0xff, 1,
    1, 2, 3, 4, 5, 6, 7, 8, 0x36, 9, 0x5d, 0x5e,
};
static const u8 bare_running[256] = {
    [8] = 0x11, 0x3b, [0x0b] = 0xe6, 0x0d, 0xff, 0x0f, 0x19, 1,
    [0x11] = 1, [0x14] = 4, [0x15] = 5, [0x1a] = 9,
};
static const u8 bare_masks[256] = {
    [8] = 0x1c, [0x0b] = 0x19, [0x0c] = 2, [0x0f] = 0x19, [0x10] = 1,
    [0x11] = 0x7f, [0x14] = 0x7f, [0x15] = 0x7f, [0x1a] = 0x7f,
};
static const u8 sample_lengths[256] = {
    [0x63] = 6, [0x75] = 6, [0x7b] = 6, [0x99] = 6, [0xab] = 3,
};
static const u8 positive_controls[] = { 0x63, 0x7b };
#else
/* S2MPG15 channels 1, 4 and 5 measure G3D, L2 and AoC. */
#define SPEEDY 1
static const u8 android_idle[256] = {
    [8] = 0x30, 0x3a, 0, 0, 0, 0xff, 0x0f, 0xbb, 9,
    1, 2, 4, 5, 8, 9, 0x22, 6, 0x35, 0x5c, 0x5d, 0x0c,
};
static const u8 bare_running[256] = {
    [8] = 0x11, 0x3b, [0x0b] = 0xcd, 0x0f, 0xff, 0x0f, 0x82, 1,
    [0x12] = 2, [0x15] = 8, [0x16] = 9,
};
static const u8 bare_masks[256] = {
    [8] = 0x1c, [0x0b] = 0x32, [0x0f] = 0x82, [0x10] = 1,
    [0x12] = 0x7f, [0x15] = 0x7f, [0x16] = 0x7f,
};
static const u8 sample_lengths[256] = {
    [0x69] = 6, [0x7b] = 6, [0x81] = 6, [0xab] = 3,
};
static const u8 positive_controls[] = { 0x81 };
#endif
static const u8 *initial;
static u8 regs[256], running[256];
static u8 ignored_reg, ignored_mask;
static u8 owner_enable;
static unsigned int denied, owner_writes;
static unsigned int calls, fault, writes, enables, disables, latches, first_disable;
static bool fail_before, stuck, cannot_stop, deny_sensor;

static void check_running(void)
{
    assert(!memcmp(regs + 8, running + 8, 21));
}

static int read_data(struct acpm_handle *h, int ipc, u8 bank, u8 reg,
                     u8 route, u8 len, u8 *data)
{
    assert(h == meter && ipc == 2 && bank == 10 && route == SPEEDY && len && len <= 8);
    if (reg >= 0x63) {
        assert(sample_lengths[reg] == len);
        assert(latches == 2);
        check_running();
    } else {
        assert((reg >= 8 && reg + len <= 10) || (reg >= 0x0b && reg + len <= 0x1d));
    }
    if (++calls == fault && fail_before) return -ETIMEDOUT;
    memcpy(data, regs + reg, len);
    return calls == fault ? -ETIMEDOUT : 0;
}

static int update(struct acpm_handle *h, int ipc, u8 bank, u8 reg,
                  u8 route, u8 value, u8 mask)
{
    assert(h == meter && ipc == 2 && bank == 10 && route == SPEEDY);
    assert(restore_needed && mask && !(value & ~mask));
    ++writes;
    if (++calls == fault && fail_before) return -ETIMEDOUT;
    if (reg == ignored_reg && mask == ignored_mask) return 0;
    if (deny_sensor && reg == 0x10) {
        ++denied;
        return -EACCES;
    }
    if (reg == 9) {
        assert(mask == 128 && value == mask);
        check_running();
        assert(++latches <= 2);
        if (stuck) regs[9] |= mask;
    } else if (reg == 8 && mask == 1) {
        if (value) {
            assert(++enables == 1 && !(regs[8] & 1));
            regs[8] |= 1;
            check_running();
        } else {
            if (!disables) first_disable = calls;
            ++disables;
            if (cannot_stop) return -EIO;
            regs[8] &= ~1;
        }
    } else {
        /* Even on a lost reply, never change routing while enabled. */
        assert(initial == bare_idle && mask == bare_masks[reg] && !(regs[8] & 3));
        assert(value == (initial[reg] & mask) || value == (running[reg] & mask));
        assert((regs[reg] & mask) != value);
        if (enables) assert(disables && value == (initial[reg] & mask));
        regs[reg] = (regs[reg] & ~mask) | value;
        /* Another owner starts after the final setup command. */
        if (owner_enable && reg == 0x10 && value == 1) {
            regs[8] |= owner_enable;
            owner_writes = writes;
        }
    }
    return calls == fault ? -ETIMEDOUT : 0;
}

static void load_fixture(void)
{
    static struct ops ops = { { read_data, update } };
    static struct acpm_handle handle = { &ops };
    meter = &handle;
    baseline = NULL;
    assert(!restore_needed && !enable_attempted && !modified);
    memcpy(running, initial == bare_idle ? bare_running : android_idle, sizeof(running));
    running[8] |= 1;
    memcpy(regs, initial, sizeof(regs));
    regs[0xab] = 0xc4;
    regs[0xac] = 9;   /* 2500 samples */
    for (unsigned int i = 0; i < ARRAY_SIZE(positive_controls); i++)
        regs[positive_controls[i]] = i + 1;
    calls = fault = writes = enables = disables = latches = first_disable = now = 0;
    ignored_reg = ignored_mask = owner_enable = denied = owner_writes = 0;
    fail_before = stuck = cannot_stop = deny_sensor = false;
}

static void reset(void)
{
    load_fixture();
    assert(!meter_identify() && baseline && !writes);
    calls = 0;
}

static void restored(void)
{
    assert(!restore_needed && !enable_attempted && !modified);
    assert(!memcmp(regs + 8, initial + 8, 21));
}

struct device {
    struct { bool is_prepared; } power;
#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
    const char *name;
    struct device *parent;
    struct device_driver *driver;
    struct device_node *of_node;
    void *data;
    void (*release)(void *);
    bool fail_registration;
#endif
};

#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
/* The main PMIC already belongs to sec-pmic-acpm. Only the parent holds ACPM. */
struct device_driver { const char *name; };
struct device_node { const char *compatible; u32 reg, ipc, speedy; };
struct platform_device { struct device dev; };
#define EPROBE_DEFER 517
#define dev_name(dev) ((dev)->name)
#define dev_get_drvdata(dev) ((dev)->data)
#define dev_info(dev, ...) ignore_log(__VA_ARGS__)
#define dev_warn(dev, ...) ignore_log(__VA_ARGS__)
#define dev_err_probe(dev, ret, ...) (ret)
#define of_machine_is_compatible(s) (!strcmp(s, "google,ZUMA SHIBA"))
#define of_device_is_compatible(node, s) (!strcmp((node)->compatible, s))

static int of_property_read_u32(struct device_node *n, const char *key, u32 *v)
{
    if (!strcmp(key, "reg")) *v = n->reg;
    else if (!strcmp(key, "acpm-ipc-channel")) *v = n->ipc;
    else if (!strcmp(key, "acpm-speedy-channel")) *v = n->speedy;
    else return -EINVAL;
    return 0;
}

static int devm_add_action_or_reset(struct device *dev, void (*fn)(void *), void *arg)
{
    assert(!dev->release && dev == &((struct platform_device *)arg)->dev);
    if (dev->fail_registration) {
        fn(arg);
        return -ENOMEM;
    }
    dev->release = fn;
    return 0;
}

#include "attach.h"

static void check_main_owner(void)
{
    load_fixture();
    struct device_driver driver = { "i2c-acpm" };
    struct device bus = { .name = "acpm_mfd_bus@15500000", .driver = &driver, .data = meter };
    struct device_node node = { "samsung,s2mpg14mfd", 0x1f, 2, 0 };
    int pmic_data = 1;
    struct platform_device pmic = { .dev = { .parent = &bus, .of_node = &node, .data = &pmic_data } };
    struct platform_device other = pmic;
    meter = NULL;

    node.compatible = "samsung,s2mpg15mfd";
    shiba_main_meter_attach(&pmic);
    node.compatible = "samsung,s2mpg14mfd";
    driver.name = "other";
    shiba_main_meter_attach(&pmic);
    driver.name = "i2c-acpm";
    bus.name = "acpm_mfd_bus@15510000";
    shiba_main_meter_attach(&pmic);
    bus.name = "acpm_mfd_bus@15500000";
    node.reg = 0x2f;
    shiba_main_meter_attach(&pmic);
    node.reg = 0x1f;
    node.ipc = 1;
    shiba_main_meter_attach(&pmic);
    node.ipc = 2;
    node.speedy = 1;
    shiba_main_meter_attach(&pmic);
    node.speedy = 0;
    assert(!calls && !owner && !meter && !pmic.dev.release);

    fault = 1;
    shiba_main_meter_attach(&pmic);
    assert(calls == 1 && !owner && !meter && !baseline && !pmic.dev.release);
    pmic.dev.fail_registration = true;
    shiba_main_meter_attach(&pmic);
    assert(calls > 1 && !owner && !meter && !baseline && !pmic.dev.release);
    assert(!writes && pmic.dev.data == &pmic_data && shiba_rail_meter_start() == -EBUSY);
    pmic.dev.fail_registration = false;

    /* Removal alone and shutdown followed by removal both restore exactly once. */
    for (int shutdown = 0; shutdown <= 1; ++shutdown) {
        load_fixture();
        meter = NULL;
        shiba_main_meter_attach(&pmic);
        assert(owner == &pmic && meter == bus.data && pmic.dev.release && !writes);
        assert(!shiba_rail_meter_start());
        unsigned int before = calls;
        shiba_main_meter_attach(&other);
        shiba_main_meter_shutdown(&other);
        assert(owner == &pmic && restore_needed && !other.dev.release && calls == before);
        if (shutdown) {
            shiba_main_meter_shutdown(&pmic);
            restored();
            assert(!owner && !meter && !baseline);
        }
        pmic.dev.release(&pmic);
        pmic.dev.release = NULL;
        restored();
        assert(!owner && !meter && !baseline && disables == 1 && pmic.dev.data == &pmic_data);
    }
}
#endif

/* Include the caller so a partial prepare or a queue failure cannot leak a run. */
#define CONFIG_SHIBA_PHOSH_DEVPM_TEST 1
#define lockdep_assert_held(p) ((void)0)
#define mutex_is_locked(p) true
#define READ_ONCE(x) (x)
#define msecs_to_jiffies(x) (x)
#define time_after_eq(a, b) ((a) >= (b))
#define pr_info(fmt, ...) do { \
    const u64 values[] = { __VA_ARGS__ }; \
    check_report(fmt, values, sizeof(values)); \
} while (0)
#define PMSG_SUSPEND 1
#define PMSG_RESUME 2
static struct device host;
static struct {
    int deadline, prepared, completed, prepare_calls, complete_calls;
    bool resuming;
} shiba_dpm;
static bool pm_freezing = true, pm_nosig_freezing = true, held, fail_prepare;
static int jiffies, reports;

static void check_report(const char *fmt, const u64 *values, size_t bytes)
{
    assert(!restore_needed && !held && !host.power.is_prepared);
    if (reports++ == 0) {
#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
        const u64 expected[] = { 20000000, 2500, 1, 3, 2, 4 };
        assert(!strcmp(fmt, "shiba-dpm: main_meter=%llu,%u,%llu,%llu,%llu,%llu\n"));
#else
        const u64 expected[] = { 20000000, 2500, 2, 3, 1 };
        assert(!strcmp(fmt, "shiba-dpm: gpu_meter=%llu,%u,%llu,%llu,%llu\n"));
#endif
        assert(bytes == sizeof(expected) && !memcmp(values, expected, bytes));
    }
}

static int dpm_prepare(int event)
{
    assert(event == 1 && restore_needed && latches == 1);
    check_running();
    held = host.power.is_prepared = true;
    shiba_dpm.prepared = shiba_dpm.prepare_calls = 1;
    return fail_prepare ? -EBUSY : 0;
}

static void dpm_complete(int event)
{
    assert(event == 2 && held && restore_needed && latches == 1);
    check_running();
    held = host.power.is_prepared = false;
    shiba_dpm.completed = shiba_dpm.complete_calls = 1;
}

int shiba_dpm_finish(struct device *, const bool *, int);
#include "lifecycle.h"

static void lifecycle(void)
{
    for (int scenario = 0; scenario < 5; scenario++) {
        reset();
        /* Distinct readings make swaps in the logged channel order visible. */
#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
        regs[0x75] = 3;
        regs[0x99] = 4;
#else
        regs[0x69] = 2;
        regs[0x7b] = 3;
#endif
        reports = jiffies = 0;
        fail_prepare = scenario == 1;
        if (scenario == 0) fault = 5;
        int ret = shiba_dpm_rehearse(&host, &held);
        assert((ret != 0) == (scenario < 2));
        if (!ret) {
            now += 20000000;
            shiba_dpm.resuming = true;
            if (scenario == 3) jiffies = shiba_dpm.deadline;
            ret = shiba_dpm_finish(&host, &held, scenario == 2 ? -EIO : 0);
        }
        assert(!held && !host.power.is_prepared && (ret == 0) == (scenario == 4));
        assert(reports == (scenario == 4 ? 2 : 0));
        assert(latches == (scenario == 0 ? 0 : scenario < 3 ? 1 : 2));
        restored();
    }
}

static void check_identification(void)
{
    load_fixture();
    assert(!meter_identify() && baseline && !writes);
    unsigned int reads = calls;
    assert(reads);
    for (unsigned int i = 1; i <= reads; ++i) {
        for (int before = 0; before <= 1; ++before) {
            load_fixture();
            fault = i;
            fail_before = before;
            assert(meter_identify() && calls >= i && !baseline && !writes);
            restored();
        }
    }

    /* Each bit of the observed profile is part of the preflight. */
    for (int reg = 8; reg <= 28; reg++) {
        if (reg == 10) continue;
        for (int bit = 0; bit < 8; bit++) {
            reset();
            regs[reg] ^= BIT(bit);
            assert(shiba_rail_meter_start() && !writes && !restore_needed);
            baseline = NULL;
            assert(meter_identify() && !baseline && !writes);
        }
    }

    /* A different valid profile after probe must also be refused. */
    reset();
    const u8 *other = initial == bare_idle ? android_idle : bare_idle;
    memcpy(regs + 8, other + 8, 21);
    assert(shiba_rail_meter_start() && !writes && !restore_needed);
}

/* An acknowledged write can still leave the old value in place. */
static void check_ignored(u8 reg, u8 mask)
{
    reset();
    ignored_reg = reg;
    ignored_mask = mask;
    assert(shiba_rail_meter_start() && !latches);
    restored();

    reset();
    assert(!shiba_rail_meter_start());
    ignored_reg = reg;
    ignored_mask = mask;
    assert(shiba_rail_meter_stop(NULL) && restore_needed);
    if (reg == 8 && mask == 1) check_running();
    assert(shiba_rail_meter_start() == -EBUSY);
    ignored_reg = ignored_mask = 0;
    assert(!meter_restore());
    restored();
}

static void check_partial_setup(void)
{
    /* A denied update did not change the sensor. Do not write it again. */
    reset();
    deny_sensor = true;
    assert(shiba_rail_meter_start() == -EACCES);
    assert(denied == 1 && !enables && !disables && !latches);
    restored();

    for (int bit = 0; bit < 2; ++bit) {
        reset();
        owner_enable = BIT(bit);
        assert(shiba_rail_meter_start() && owner_writes && !enable_attempted);
        assert(meter_restore() && restore_needed && modified);
        assert(shiba_rail_meter_start() == -EBUSY);
        assert(writes == owner_writes && (regs[8] & 3) == owner_enable);
        regs[8] &= ~owner_enable;
        assert(!meter_restore());
        restored();
    }
}

static void check_profile(void)
{
    struct shiba_rail_sample s;
#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
    check_main_owner();
#endif
    check_identification();
    check_ignored(8, 1);
    if (initial == bare_idle) {
        check_partial_setup();
        for (unsigned int i = 0; i < ARRAY_SIZE(bare_masks); ++i)
            if (bare_masks[i]) check_ignored(i, bare_masks[i]);
    }
    reset();
#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
    memset(regs + 0x75, 255, 6);
    regs[0x99] = 3;
#else
    memset(regs + 0x7b, 255, 6);
#endif
    assert(!shiba_rail_meter_start());
    assert(shiba_rail_meter_start() == -EBUSY);
    now += 20000000;
    assert(!shiba_rail_meter_stop(&s));
#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
    assert(s.mif == 1 && s.cpucl0 == (1ULL << 41) - 1 && s.vdd_int == 2 && s.cpucl0_m == 3);
#else
    assert(s.g3d == 0 && s.l2 == (1ULL << 41) - 1 && s.aoc == 1);
#endif
    assert(s.elapsed_us == 20000000 && s.count == 2500);
    assert(latches == 2 && enables == 1 && disables == 1);
    assert(shiba_rail_meter_stop(&s) == -ENODEV);
    restored();

    /* Fail every transaction once, including lost replies to applied writes. */
    unsigned int total = calls;
    unsigned int cleanup = first_disable;
    assert(cleanup && cleanup < total);
    for (unsigned int i = 1; i <= total; ++i) {
        for (int before = 0; before <= 1; ++before) {
            reset();
            fault = i;
            fail_before = before;
            int ret = shiba_rail_meter_start();
            if (!ret) {
                now += 20000000;
                ret = shiba_rail_meter_stop(&s);
            }
            assert(calls >= i);
            /* Only a recovered cleanup failure may still yield a sample. */
            if (!ret) {
                assert(i >= cleanup && latches == 2 && s.elapsed_us == 20000000 && s.count == 2500);
#ifdef CONFIG_SHIBA_PHOSH_MAIN_METER_TEST
                assert(s.mif == 1 && !s.cpucl0 && s.vdd_int == 2 && !s.cpucl0_m);
#else
                assert(!s.g3d && !s.l2 && s.aoc == 1);
#endif
            }
            restored();
        }
    }

    reset();
    assert(!shiba_rail_meter_start());
    assert(!shiba_rail_meter_stop(NULL) && latches == 1);
    restored();
    for (unsigned int i = 0; i < ARRAY_SIZE(positive_controls); i++) {
        reset();
        assert(!shiba_rail_meter_start());
        now += 20000000;
        regs[positive_controls[i]] = 0;
        assert(shiba_rail_meter_stop(&s) == -ENODATA);
        restored();
    }
    for (int i = 0; i < 4; ++i) {
        reset();
        assert(!shiba_rail_meter_start());
        now += i == 0 ? 1000000 : 20000000;
        if (i == 1) regs[0xab] = regs[0xac] = 0;
        if (i == 2) regs[0xac]++;
        /* Corrupt a bit outside the driver's write mask. */
        if (i == 3) regs[0x15] ^= 0x80;
        assert(shiba_rail_meter_stop(&s));
        assert(!(regs[8] & 1));
        if (i == 3) {
            assert(restore_needed && (regs[0x15] & 0x80));
            regs[0x15] ^= 0x80;
            assert(!meter_restore());
        }
        restored();
    }
    reset();
    stuck = true;
    assert(shiba_rail_meter_start() && now < 250000 && !(regs[8] & 1));
    assert(restore_needed && shiba_rail_meter_start() == -EBUSY);
    regs[9] = initial[9];
    assert(!meter_restore());
    restored();
    reset();
    assert(!shiba_rail_meter_start());
    cannot_stop = true;
    assert(shiba_rail_meter_stop(NULL) && disables == 2 && restore_needed);
    check_running();
    assert(shiba_rail_meter_start() == -EBUSY);
    cannot_stop = false;
    assert(!meter_restore());
    restored();
    lifecycle();
}

int main(void)
{
    struct shiba_rail_sample s;
    assert(shiba_rail_meter_start() && shiba_rail_meter_stop(&s));
    initial = android_idle;
    check_profile();
    initial = bare_idle;
    check_profile();
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("linux", type=Path)
    linux = parser.parse_args().linux
    header = (linux / "include/linux/soc/samsung/shiba-noirq.h").read_text()
    shared = (linux / "drivers/soc/samsung/shiba-rail-meter.c").is_file()
    driver = "rail" if shared else "gpu"
    source = (linux / f"drivers/soc/samsung/shiba-{driver}-meter.c").read_text()
    struct = header[header.index(f"struct shiba_{driver}_sample {{"):].split("};", 1)[0] + "};\n"
    probe = source.index("static struct platform_device *owner;" if shared else "static int shiba_meter_probe(")
    code = source[source.index("#define METER_BANK"):probe]
    pm = (linux / "drivers/base/power/main.c").read_text()
    lifecycle = pm[pm.index("int shiba_dpm_rehearse("):pm.index("\n}", pm.index("int shiba_dpm_finish(")) + 2]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "meter.h").write_text(struct + code)
        if shared:
            (work / "attach.h").write_text(source[probe:])
        (work / "lifecycle.h").write_text(lifecycle)
        (work / "meter.c").write_text(MODEL)
        cc = shlex.split(os.getenv("CC", "cc"))
        if not shared:
            cc.append("-DLEGACY_GPU_METER")
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        for profile in (("GPU", "MAIN") if shared else ("GPU",)):
            subprocess.run([*cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                            f"-DCONFIG_SHIBA_PHOSH_{profile}_METER_TEST=1", "meter.c", "-o", "meter"],
                           cwd=work, check=True)
            subprocess.run(["./meter"], cwd=work, timeout=5, check=True)
            print(f"Phosh {profile} meter routing, sample bounds and fault recovery passed")


if __name__ == "__main__":
    main()
