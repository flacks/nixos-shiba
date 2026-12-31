#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the Phosh noirq callback checks with synthetic platform devices."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile


def section(source, start, end="\n}"):
    first = source.index(start)
    return source[first:source.index(end, first) + len(end)] + "\n"


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <string.h>

#define CONFIG_SHIBA_PHOSH_CALLBACKS_TEST 1
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define BIT(i) (1U << (i))
#define GENMASK(h, l) ((BIT((h) + 1) - 1) & ~(BIT(l) - 1))
enum { PM_EVENT_SUSPEND = 2, PM_EVENT_RESUME = 16 };
typedef struct { int event; } pm_message_t;
#define PMSG_SUSPEND ((pm_message_t){ PM_EVENT_SUSPEND })
#define PMSG_RESUME ((pm_message_t){ PM_EVENT_RESUME })
struct device;
typedef int (*pm_callback_t)(struct device *);
struct dev_pm_ops { pm_callback_t suspend_noirq, resume_noirq; };
struct domain { struct dev_pm_ops ops; };
struct layer { const struct dev_pm_ops *pm; };
struct driver { const char *name; const struct dev_pm_ops *pm; };
struct device_node { const char *compatible[2]; };
struct device {
    const char *name;
    const struct device_node *of_node;
    void *data;
    struct device *parent;
    struct driver *driver;
    struct domain *pm_domain;
    struct layer *bus, *type, *class;
    struct { bool syscore, direct_complete, wakeirq, is_noirq_suspended; } power;
    bool skip;
};
static struct layer platform_bus_type;
#define dev_name(d) ((d)->name)
#define dev_pm_skip_suspend(d) ((d)->skip)
#define dev_get_drvdata(d) ((d)->data)
static int of_property_match_string(const struct device_node *node, const char *key,
                                    const char *value)
{
    assert(!strcmp(key, "compatible"));
    for (unsigned int i = 0; i < ARRAY_SIZE(node->compatible); i++)
        if (node->compatible[i] && !strcmp(node->compatible[i], value))
            return i;
    return -ENODATA;
}
#define of_device_is_compatible(node, compat) (of_property_match_string(node, "compatible", compat) >= 0)

/* Count every generic adapter, clock or controller operation. */
static int generic, zuma_hsi2c_data, other_variant;
static struct exynos5_i2c { int *variant; } controller = { &zuma_hsi2c_data };
#define i2c_mark_adapter_suspended(a) generic++
#define i2c_mark_adapter_resumed(a) generic++
#define clk_unprepare(c) generic++
#define clk_prepare_enable(c) (++generic, 0)
#define clk_disable(c) generic++
#define clk_disable_unprepare(c) generic++
#define exynos5_hsi2c_clock_setup(c) (++generic, 0)
#define exynos5_i2c_init(c) generic++
#define NOIRQ_SYSTEM_SLEEP_PM_OPS(s, r) .suspend_noirq = s, .resume_noirq = r,
#define RUNTIME_PM_OPS(...)
static int forced;
#define pm_runtime_force_suspend(d) (++forced, -EOPNOTSUPP)
#define pm_runtime_force_resume(d) (++forced, -EOPNOTSUPP)

#include "operations.h"

static int suspend(struct device *dev) { assert(dev); return 0; }
static int resume(struct device *dev) { assert(dev); return 0; }
static const struct dev_pm_ops pmu = { suspend, resume }, usi = { NULL, resume };
static struct driver drivers[] = {
    [SHIBA_PMU] = { "exynos-pmu", &pmu },
    [SHIBA_HSI2C] = { "exynos5-hsi2c", &exynos5_i2c_dev_pm_ops },
    [SHIBA_USI_I2C] = { "exynos-usi", &usi },
    [SHIBA_USI_SPI] = { "exynos-usi", &usi },
    [SHIBA_AMBA] = { "simple-pm-bus", &simple_pm_bus_pm_ops },
    [SHIBA_ODM] = { "simple-pm-bus", &simple_pm_bus_pm_ops },
    [SHIBA_UFS_BUS] = { "simple-pm-bus", &simple_pm_bus_pm_ops },
    [SHIBA_USB_BUS] = { "simple-pm-bus", &simple_pm_bus_pm_ops },
};
#define PLATFORM(id, label, compat) [id] = { .name = label, .of_node = &(struct device_node){{compat}}, \
    .driver = &drivers[id], .bus = &platform_bus_type }
static struct device devices[] = {
    PLATFORM(SHIBA_PMU, "15460000.system-controller", "google,zuma-pmu"),
    PLATFORM(SHIBA_HSI2C, "10cb0000.i2c", "google,zuma-hsi2c"),
    PLATFORM(SHIBA_USI_I2C, "10cb00c0.usi", "google,zuma-usi"),
    PLATFORM(SHIBA_USI_SPI, "111d00c0.usi", "google,zuma-usi"),
    PLATFORM(SHIBA_AMBA, "amba", "arm,amba-bus"),
    PLATFORM(SHIBA_ODM, "odm", "simple-bus"),
    PLATFORM(SHIBA_UFS_BUS, "shiba-ufs-handoff", "simple-bus"),
    PLATFORM(SHIBA_USB_BUS, "shiba-usb-handoff", "simple-bus"),
};
static const unsigned int buses = BIT(SHIBA_AMBA) | BIT(SHIBA_ODM) | BIT(SHIBA_UFS_BUS) | BIT(SHIBA_USB_BUS);
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
enum { IRQ_COUNT = 13 };
struct shiba_idle_report { bool fallback; };
static bool armed, request_key;
static unsigned int power_waits;
#else
enum { IRQ_COUNT = 14 };
#endif
static struct {
    int owner, irqs, masked, unmasked;
    unsigned int noirq_calls, restore_calls, late, syscore, noirq, restored;
    struct shiba_callback_set callbacks;
#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
    unsigned long long timer_ns;
    unsigned int fired_us, completed_us;
    int still_masked, idle, idle_masked;
#endif
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
    unsigned long deadline;
    int power_irq, power_masked;
    struct shiba_idle_report power;
#endif
} shiba_dpm;
static int current = 1, async_error;
static bool held, locked, masked;
static unsigned int holds, calls[2], omit[2], fail[2], bind[2];
static int dpm_run_callback(pm_callback_t cb, struct device *dev, pm_message_t state,
                            const char *info)
{
    bool up = state.event == PM_EVENT_RESUME;
    assert(info && held && masked);
    unsigned int bit = BIT(dev - devices);
    assert(!(calls[up] & bit));
    calls[up] |= bit;
    return fail[up] & bit ? -ETIMEDOUT : cb(dev);
}

#include "helpers.h"

#define mutex_lock(m) do { assert(!locked); locked = true; } while (0)
#define mutex_unlock(m) do { assert(locked); locked = false; } while (0)
#define list_for_each_entry(d, head, member) \
    for ((d) = devices; (d) < devices + ARRAY_SIZE(devices); (d)++)
#define dev_warn(...) ((void)0)
#define pr_warn(...) ((void)0)
#define time_after_eq(a, b) false
#define READ_ONCE(x) (x)
static int shiba_tcpm_quiesce(bool acquire)
{
    assert(!locked && held != acquire && !masked);
    held = acquire;
    holds += acquire;
    return 0;
}

static int shiba_dpm_irqs(bool expected)
{
    assert(held && masked == expected);
    return IRQ_COUNT;
}

/* Simulate the core list walk, counting attempts separately from successes.
 * The I2C child suspends before its USI parent and resumes after it.
 */
static const unsigned int order[] = {
    SHIBA_HSI2C, SHIBA_USI_I2C, SHIBA_USI_SPI, SHIBA_PMU,
    SHIBA_UFS_BUS, SHIBA_USB_BUS, SHIBA_ODM, SHIBA_AMBA
};
static int dispatch(unsigned int id, pm_message_t state)
{
    struct device *dev = &devices[id];
    bool up = state.event == PM_EVENT_RESUME;
    pm_callback_t cb = pm_noirq_op(dev->driver->pm, state);
    if (omit[up] & BIT(id))
        cb = NULL;
    if (cb) {
        if (up)
            shiba_dpm.restore_calls++;
        else
            shiba_dpm.noirq_calls++;
    }
    /* A formerly transparent bus gained driver data since preflight. */
    if (bind[up] & BIT(id)) {
        assert(!dev->data);
        dev->data = dev;
    }
    int ret = shiba_noirq_run(cb, dev, state, "noirq driver ");
    if (bind[up] & BIT(id)) {
        dev->data = NULL;
        assert(ret == -EBUSY);
    } else {
        assert(ret == (fail[up] & BIT(id) ? -ETIMEDOUT : 0));
    }
    return ret;
}

static void dpm_resume_noirq(pm_message_t state)
{
    assert(masked && state.event == PM_EVENT_RESUME);
    while (shiba_dpm.restored < shiba_dpm.noirq) {
        unsigned int id = order[shiba_dpm.noirq - ++shiba_dpm.restored];
        if (dispatch(id, state))
            async_error = -EIO;
    }
    masked = false;
}

static int dpm_suspend_noirq(pm_message_t state)
{
    assert(held && !masked && state.event == PM_EVENT_SUSPEND);
    masked = true;
    for (unsigned int i = 0; i < ARRAY_SIZE(order); i++) {
        int ret = dispatch(order[i], state);
        if (ret) {
            dpm_resume_noirq(PMSG_RESUME);
            return ret;
        }
        shiba_dpm.noirq++;
    }
    return 0;
}

#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
enum wait_case { OK, TIMEOUT, BROKEN_SUSPEND, EARLY_RESUME, IDLE_ERROR,
                 LATE_RESUME, KEY_WAKE, POWER_ERROR, OVERRUN, DISARM_ERROR };
static enum wait_case scenario;
static unsigned int timers, waits, drains;
typedef unsigned long long u64;
static u64 now;
struct timer_list { bool armed; };
static unsigned long jiffies;
#define msecs_to_jiffies(n) (n)
#define NSEC_PER_MSEC 1000000ULL
#define NSEC_PER_USEC 1000ULL
#define ktime_get_boottime_ns() now
#define init_completion(c) ((void)0)
#define timer_setup_on_stack(t, fn, flags) ((t)->armed = false)
#define timer_destroy_on_stack(t) assert(!(t)->armed)
#define wait_for_completion_timeout(c, limit) ((void)assert((limit) == 500), scenario != TIMEOUT)
static void mod_timer(struct timer_list *t, unsigned long expiry)
{
    assert(held && masked && !t->armed && !timers && expiry == 201);
    assert(calls[0] == SHIBA_SUSPEND_MASK && !calls[1]);
    timers++;
    t->armed = true;
    now += expiry * NSEC_PER_MSEC;
    shiba_dpm.timer_ns = now;
}
static void timer_delete_sync(struct timer_list *t)
{
    assert(t->armed && !drains);
    t->armed = false;
    drains++;
    if (scenario == BROKEN_SUSPEND)
        shiba_dpm.callbacks.failed = true;
    if (scenario == EARLY_RESUME)
        shiba_dpm.restore_calls++;
}
#include "timers.h"
static int shiba_dpm_idle_wait(int *idle)
{
    assert(idle == &shiba_dpm.idle && held && masked && drains == 1 && !waits);
    assert(shiba_dpm_wait_ready() && shiba_dpm.still_masked == IRQ_COUNT);
    waits++;
    if (scenario == LATE_RESUME)
        shiba_dpm.restore_calls++;
    return scenario == IDLE_ERROR ? -EIO : 0;
}
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
static int shiba_dpm_power_arm(void)
{
    assert(held && !masked && !armed);
    armed = true;
    return 91;
}
static int shiba_dpm_power_disarm(void)
{
    assert(held && !masked && armed);
    armed = false;
    return scenario == DISARM_ERROR ? -EIO : 0;
}
static int shiba_dpm_power_wait(unsigned int irq, struct shiba_idle_report *report)
{
    assert(irq == 91 && report == &shiba_dpm.power && held && armed && masked);
    assert(shiba_dpm_wait_ready() && waits == 1 && !power_waits);
    power_waits++;
    report->fallback = scenario != KEY_WAKE;
    /* A valid return just below the wall-clock limit can span the last tick. */
    jiffies += scenario == KEY_WAKE ? 3500 : EXPECTED_WAIT_MS + EXPECTED_MARGIN_MS + (scenario == OVERRUN);
    return scenario == POWER_ERROR ? -EIO : 0;
}
static bool shiba_phosh_power_requested(void)
{
    assert(held && armed && masked && power_waits == 1 && !calls[1]);
    return request_key;
}
#define pm_wakeup_irq() 0
#define pm_wakeup_pending() false
#include "power.h"
#endif
#endif

#include "cycle.h"

static void reset(void)
{
    assert(!held && !locked && !masked && !generic && !forced);
    memset(&shiba_dpm, 0, sizeof(shiba_dpm));
    shiba_dpm.owner = current;
    shiba_dpm.late = ARRAY_SIZE(devices);
    async_error = holds = 0;
#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
    scenario = OK;
    now = jiffies = timers = waits = drains = 0;
#endif
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
    assert(!armed);
    power_waits = 0;
    request_key = false;
#endif
    for (int i = 0; i < 2; i++)
        calls[i] = omit[i] = fail[i] = bind[i] = 0;
}

static void cycle(int result, unsigned int expected_holds)
{
    assert(shiba_dpm_noirq_cycle() == result);
    assert(holds == expected_holds && !held && !locked && !masked && !generic && !forced);
    if (!expected_holds)
        assert(!calls[0] && !calls[1]);
#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
    if (!result)
        assert(timers == 1 && waits == 1 && drains == 1 && shiba_dpm.idle_masked == IRQ_COUNT);
    if (!expected_holds || omit[0] || fail[0] || bind[0])
        assert(!timers && !waits);
#endif
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
    assert(!armed);
    if (!result)
        assert(power_waits == 1 && shiba_dpm.power_masked == IRQ_COUNT &&
               shiba_dpm.deadline == (request_key ? 3500 : EXPECTED_WAIT_MS + EXPECTED_MARGIN_MS) &&
               shiba_dpm.power.fallback != request_key);
#endif
}

#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
static void timed_failures(void)
{
    reset();
    shiba_dpm.noirq_calls = 6;
    assert(!shiba_dpm_wait_ready());
    shiba_dpm.callbacks.done[0] = SHIBA_SUSPEND_MASK;
    assert(shiba_dpm_wait_ready());
    shiba_dpm.callbacks.done[1] = BIT(SHIBA_PMU);
    assert(!shiba_dpm_wait_ready());
    for (int i = TIMEOUT; i <= IDLE_ERROR; i++) {
        reset();
        scenario = i;
        cycle(-EIO, 1);
        assert(timers == 1 && drains == 1 && waits == (i == IDLE_ERROR));
        assert(calls[1] == SHIBA_RESUME_MASK && shiba_dpm.unmasked == IRQ_COUNT);
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
        assert(!power_waits);
#endif
    }
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
    for (int i = LATE_RESUME; i <= DISARM_ERROR; i++) {
        reset();
        scenario = i;
        cycle(i == OVERRUN ? -ETIMEDOUT : -EIO, 1);
        assert(power_waits == (i != LATE_RESUME));
        assert(calls[1] == SHIBA_RESUME_MASK && shiba_dpm.unmasked == IRQ_COUNT);
    }
    for (int i = 0; i < 2; i++) {
        reset();
        request_key = true;
        scenario = i ? KEY_WAKE : OK;
        cycle(i ? 0 : -EIO, 1);
        assert(power_waits == 1 && calls[1] == SHIBA_RESUME_MASK);
        assert(shiba_dpm.unmasked == IRQ_COUNT);
    }
#endif
}
#endif

static void inventory(void)
{
    struct shiba_callback_set *set = &shiba_dpm.callbacks;
    struct layer foreign = {}, wrapper = { &usi };
    struct domain domain = { .ops = { .suspend_noirq = suspend } };
    struct dev_pm_ops suspend_only = { .suspend_noirq = suspend };
    struct driver wrong = { "unknown", &pmu }, empty = { "unknown", NULL };
    struct device_node unknown = {{ "google,other" }};
    struct device other = { .name = "unrelated", .driver = &empty };

    reset();
    assert(!shiba_noirq_check(set, &other));
    other.driver = NULL;
    assert(!shiba_noirq_check(set, &other));
    for (unsigned int i = 0; i < ARRAY_SIZE(devices); i++) {
        struct device *dev = &devices[i];
#define REJECT(field, value, error) do { \
    __auto_type saved = dev->field; \
    reset(); \
    dev->field = (value); \
    cycle(error, 0); \
    dev->field = saved; \
} while (0)
        REJECT(name, "other", -EBUSY);
        REJECT(driver, &wrong, -EBUSY);
        REJECT(driver, NULL, -ENODEV);
        REJECT(driver, &empty, -ENODEV);
        REJECT(of_node, NULL, -EBUSY);
        REJECT(of_node, &unknown, -EBUSY);
        REJECT(bus, &foreign, -EBUSY);
        REJECT(skip, true, -EBUSY);
        REJECT(power.syscore, true, -ENODEV);
        REJECT(power.direct_complete, true, -ENODEV);
        REJECT(pm_domain, &domain, -EBUSY);
        REJECT(type, &wrapper, -EBUSY);
        REJECT(class, &wrapper, -EBUSY);
        REJECT(bus->pm, &usi, -EBUSY);
        REJECT(driver->pm, &suspend_only, -EBUSY);
        REJECT(driver->pm, i == SHIBA_USI_I2C || i == SHIBA_USI_SPI ? &pmu : &usi, -EBUSY);
        if (buses & BIT(i)) {
            struct device_node fallback = {{ "google,other", dev->of_node->compatible[0] }};
            REJECT(of_node, &fallback, -EBUSY);
            REJECT(data, dev, -EBUSY);
        }
        if (i == SHIBA_HSI2C)
            REJECT(parent, &devices[SHIBA_USI_SPI], -ENODEV);
#undef REJECT
        reset();
        assert(!shiba_noirq_check(set, dev));
        struct device duplicate = *dev;
        assert(shiba_noirq_check(set, &duplicate) == -EINVAL);
        assert(set->devices[i] == dev && !shiba_noirq_ready(set));
    }
    /* An empty domain shadows the class wrapper, as in the PM core. */
    reset();
    domain.ops = (struct dev_pm_ops){};
    devices[SHIBA_PMU].pm_domain = &domain;
    devices[SHIBA_PMU].class = &wrapper;
    cycle(0, 1);
    devices[SHIBA_PMU].pm_domain = NULL;
    devices[SHIBA_PMU].class = NULL;
}

static void run_guards(void)
{
    struct shiba_callback_set *set = &shiba_dpm.callbacks;
    struct device *dev = &devices[SHIBA_PMU], copy = *dev;
    struct dev_pm_ops changed = pmu;
    reset();
    assert(!shiba_noirq_check(set, dev));
#define BLOCK(cb, device, state) do { \
    set->failed = false; \
    assert(shiba_noirq_run(cb, device, state, "noirq driver ") == -EBUSY); \
    assert(set->failed && !set->done[0] && !set->done[1]); \
} while (0)
    BLOCK(suspend, &copy, PMSG_SUSPEND);
    BLOCK(suspend, dev, PMSG_RESUME);
    BLOCK(resume, dev, PMSG_SUSPEND);
    BLOCK(suspend, dev, ((pm_message_t){ 0 }));
    current++;
    BLOCK(suspend, dev, PMSG_SUSPEND);
    current--;
    dev->driver = NULL;
    BLOCK(suspend, dev, PMSG_SUSPEND);
    dev->driver = copy.driver;
    dev->driver->pm = &changed;
    BLOCK(suspend, dev, PMSG_SUSPEND);
    dev->driver->pm = &pmu;
#undef BLOCK
    reset();
    cycle(0, 1);
    assert(shiba_dpm.noirq_calls == 6 && shiba_dpm.restore_calls == 8);
    assert(calls[0] == (BIT(SHIBA_PMU) | BIT(SHIBA_HSI2C) | buses));
    assert(calls[1] == (calls[0] | BIT(SHIBA_USI_I2C) | BIT(SHIBA_USI_SPI)));
    assert(set->done[0] == calls[0] && set->done[1] == calls[1] && !set->failed);
    assert(shiba_noirq_run(suspend, dev, PMSG_SUSPEND, "") == -EBUSY && set->failed);
    set->failed = false;
    assert(shiba_noirq_run(resume, dev, PMSG_RESUME, "") == -EBUSY && set->failed);
}

static void failures(void)
{
    struct shiba_callback_set *set = &shiba_dpm.callbacks;
    for (unsigned int up = 0; up < 2; up++) {
        unsigned int expected = up ? SHIBA_RESUME_MASK : SHIBA_SUSPEND_MASK;
        unsigned int prior = 0;
        for (unsigned int j = 0; j < ARRAY_SIZE(order); j++) {
            unsigned int i = order[j];
            /* A failed suspend unwinds only devices already visited. */
            unsigned int resumed = up ? SHIBA_RESUME_MASK : prior;
            prior |= BIT(i);
            if (!(expected & BIT(i)))
                continue;
            reset();
            omit[up] = BIT(i);
            cycle(-EIO, 1);
            assert(!set->failed && set->done[up] == (expected & ~BIT(i)));
            reset();
            fail[up] = BIT(i);
            cycle(-EIO, 1);
            assert(set->failed && (calls[up] & BIT(i)) && !(set->done[up] & BIT(i)));
            assert(calls[1] == resumed && set->done[1] == (resumed & ~BIT(i)));
            if (buses & BIT(i)) {
                reset();
                bind[up] = BIT(i);
                cycle(-EIO, 1);
                assert(set->failed && !(calls[up] & BIT(i)) && !(set->done[up] & BIT(i)));
                assert(calls[1] == (resumed & ~BIT(i)) && set->done[1] == calls[1]);
            }
        }
    }
}

int main(void)
{
    devices[SHIBA_HSI2C].data = &controller;
    devices[SHIBA_HSI2C].parent = &devices[SHIBA_USI_I2C];
    inventory();
    run_guards();
    failures();
#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
    timed_failures();
#endif
    /* The real bus callbacks would touch runtime PM on a managed bus. */
    devices[SHIBA_AMBA].data = &devices[SHIBA_AMBA];
    assert(simple_pm_bus_suspend(&devices[SHIBA_AMBA]) == -EOPNOTSUPP && forced == 1);
    assert(simple_pm_bus_resume(&devices[SHIBA_AMBA]) == -EOPNOTSUPP && forced == 2);
    /* Positive control for the operation counter on a non-Zuma variant. */
    controller.variant = &other_variant;
    assert(!exynos5_i2c_suspend_noirq(&devices[SHIBA_HSI2C]) && generic);
    generic = 0;
    assert(!exynos5_i2c_resume_noirq(&devices[SHIBA_HSI2C]) && generic);
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    drivers = args.kernel / "drivers"
    power = (drivers / "base/power/main.c").read_text()
    i2c = (drivers / "i2c/busses/i2c-exynos5.c").read_text()
    bus = (drivers / "bus/simple-pm-bus.c").read_text()
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "operations.h").write_text(
            section(power, "enum shiba_callback_id {", "\n#endif").removesuffix("#endif\n") +
            section(power, "static pm_callback_t pm_noirq_op(") +
            section(bus, "static int simple_pm_bus_suspend(", "\n};") +
            section(i2c, "static int exynos5_i2c_suspend_noirq(", "\n};"))
        (work / "helpers.h").write_text(
            section(power, "static int shiba_noirq_check(") +
            section(power, "static bool shiba_noirq_ready(") +
            section(power, "static int shiba_noirq_run("))
        (work / "cycle.h").write_text(section(power, "static int shiba_dpm_noirq_cycle("))
        binary = work / "model"
        (work / "timers.h").write_text(section(power, "static bool shiba_dpm_wait_ready(") +
                                        section(power, "static int shiba_dpm_timer_wait("))
        timers = ["-DCONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST", "-DCONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST"]
        modes = [[], timers]
        if "static int shiba_dpm_power_cycle(" in power:
            cycle = section(power, "static int shiba_dpm_power_cycle(")
            wake = [*timers, "-DCONFIG_SHIBA_PHOSH_POWER_WAKE_TEST", "-DCONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST"]
            modes.append([*wake, "-DEXPECTED_WAIT_MS=7000", "-DEXPECTED_MARGIN_MS=500"])
            header = (args.kernel / "include/linux/soc/samsung/shiba-noirq.h").read_text()
            if "CONFIG_SHIBA_PHOSH_METER_TEST" in header:
                limits = header.split("#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST\n", 1)[1]
                cycle = limits.split("#ifdef CONFIG_SHIBA_PHOSH_CALLBACKS_TEST", 1)[0] + cycle
                meter = [*wake, "-DCONFIG_SHIBA_PHOSH_METER_TEST"]
                modes.append([*meter, "-DEXPECTED_WAIT_MS=10000", "-DEXPECTED_MARGIN_MS=500"])
                if "CONFIG_SHIBA_PHOSH_METER_LONG_TEST" in header:
                    modes.append([*meter, "-DCONFIG_SHIBA_PHOSH_METER_LONG_TEST",
                                  "-DEXPECTED_WAIT_MS=18000", "-DEXPECTED_MARGIN_MS=2500"])
            (work / "power.h").write_text(cycle)
        for extra in modes:
            subprocess.run([*cc, *flags, *extra, "-I", work, "-x", "c", "-", "-o", binary],
                           input=MODEL, text=True, check=True)
            subprocess.run([binary], check=True, timeout=15)
    print(f"Phosh noirq callbacks: {len(modes)} profiles, dispatch, unwind and Zuma I2C bypass passed")


if __name__ == "__main__":
    main()
