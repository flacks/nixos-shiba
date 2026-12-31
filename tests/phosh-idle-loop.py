#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the Shiba suspend-to-idle loop with deterministic host wakeups."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile


def extract(kernel, power=False):
    source = (kernel / "kernel/power/suspend.c").read_text()
    header = (kernel / "include/linux/soc/samsung/shiba-noirq.h").read_text()

    def structure(text, name):
        start = text.index("struct " + name + " {")
        return text[start:text.index("\n};", start) + 3] + "\n"

    def body(signature, text=source):
        start = text.index("\n" + signature + "(")
        return text[start:text.index("\n}", start) + 2] + "\n"

    code = header + "\n" + structure(source, "shiba_idle_probe")
    code += "".join(body(name) for name in (
        "static void s2idle_begin", "static void s2idle_enter",
        "static void s2idle_loop", "void s2idle_wake", "static void shiba_idle_fire",
        "static void shiba_idle_fallback", "int shiba_dpm_idle_wait"))
    if power:
        code += body("int shiba_dpm_power_wait")
        if "CONFIG_SHIBA_PHOSH_TICK_TEST" in code:
            clock = (kernel / "drivers/clocksource/arm_arch_timer.c").read_text()
            code += "\n#ifdef CONFIG_SHIBA_PHOSH_TICK_TEST\n"
            code += body("int shiba_arch_timer_counts", clock) + "#endif\n"
        if "CONFIG_SHIBA_PHOSH_DOMAIN_TEST" in code:
            pmu = (kernel / "drivers/soc/samsung/exynos-pmu.c").read_text()
            code += "\n#ifdef CONFIG_SHIBA_PHOSH_DOMAIN_TEST\n"
            code += body("static int shiba_domain_sample", pmu)
            code += body("int shiba_pmu_domains", pmu) + "#endif\n"
    return code


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint64_t u64;
enum scenario { NORMAL, BOUNDS, EARLY, LATE, LATE_TASK, FALLBACK, EXTERNAL,
                BEFORE_ENTER, BEFORE_WAIT, BACKUP_RACE, PRIMARY_RACE, BACKWARDS,
                PENDING_EXIT, IRQ_EXIT, KEY, KEY_EARLY, KEY_LATE, KEY_NO_ENTRY, KEY_TIMEOUT,
                KEY_SHORT_TIMER, KEY_LONG_TIMER, KEY_TIMER_MIN, KEY_TIMER_MAX, KEY_LAST,
                KEY_RACE, KEY_WRONG, KEY_OTHER };
enum { WAIT_US = EXPECTED_WAIT_MS * 1000, LIMIT_US = WAIT_US + EXPECTED_MARGIN_MS * 1000 };
static enum scenario test;
enum s2idle_states { S2IDLE_STATE_NONE, S2IDLE_STATE_ENTER, S2IDLE_STATE_WAKE };
static enum s2idle_states s2idle_state;
static const struct platform_s2idle_ops { bool (*wake)(void); void (*check)(void); } *s2idle_ops;
static bool s2idle_lock, s2idle_wait_head;
static unsigned int pending, wakes, cancels, kicks, waits;
static unsigned int wake_irq;
static bool system_transition_mutex = true;
#define lockdep_assert_held(p) assert(*(p))
#define pm_wakeup_irq() wake_irq
static void trace_enter(bool entering);
#define trace_suspend_resume(name, event, entering) trace_enter(entering)
#define raw_spin_lock_irq(p) do { assert(!*(p)); *(p) = true; } while (0)
#define raw_spin_unlock_irq(p) do { assert(*(p)); *(p) = false; } while (0)
#define raw_spin_lock_irqsave(p, flags) do { (flags) = 1; raw_spin_lock_irq(p); } while (0)
#define raw_spin_unlock_irqrestore(p, flags) do { assert(flags); raw_spin_unlock_irq(p); } while (0)
#define pm_pr_dbg(...) ((void)0)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))

static void s2idle_wait(void);
static void fire_primary(void);
#define swait_event_exclusive(q, condition) do { \
    assert(&(q) == &s2idle_wait_head && !s2idle_lock); \
    if (!(condition)) s2idle_wait(); \
    assert(condition); \
} while (0)

static void swake_up_one(bool *head)
{
    assert(s2idle_lock && head == &s2idle_wait_head && s2idle_state == S2IDLE_STATE_WAKE);
    wakes++;
}

static void wake_up_all_idle_cpus(void)
{
    assert(!s2idle_lock && kicks < 2);
    assert(s2idle_state == (kicks ? S2IDLE_STATE_WAKE : S2IDLE_STATE_ENTER));
    kicks++;
    if (test == BEFORE_WAIT && kicks == 1)
        fire_primary();
}

void s2idle_wake(void);

static void pm_system_wakeup(void)
{
    pending++;
    s2idle_wake();
}

static bool pm_wakeup_pending(void)
{
    return pending != 0;
}

static void pm_system_cancel_wakeup(void)
{
    assert(pending);
    pending--;
    cancels++;
}

struct timer_list {
    void (*fire)(struct timer_list *);
    bool armed, drained;
};
static struct timer_list *primary, *backup;
static unsigned int setups, drains, destroys;
static unsigned long jiffies;
static u64 elapsed_us;
#define NSEC_PER_USEC 1000ULL
#define NSEC_PER_MSEC 1000000ULL
#define ktime_get_boottime_ns() ((10000000ULL + elapsed_us) * NSEC_PER_USEC)
#define msecs_to_jiffies(ms) (ms)
#define timer_container_of(var, t, member) \
    ((typeof(var))((char *)(t) - offsetof(typeof(*var), member)))

static void timer_setup_on_stack(struct timer_list *t, void (*fire)(struct timer_list *), int flags)
{
    assert(!flags && setups < 2 && !s2idle_lock);
    *t = (struct timer_list){ .fire = fire };
    setups++;
}

static int mod_timer(struct timer_list *t, unsigned long expires)
{
    assert(!t->armed && !t->drained && !s2idle_lock);
    if (expires == jiffies + (test >= KEY ? EXPECTED_WAIT_MS + 1 : 201)) {
        assert(!primary);
        primary = t;
    } else {
        assert(expires == jiffies + 421 && !backup);
        backup = t;
    }
    t->armed = true;
    return 0;
}

static void fire(struct timer_list *t, u64 when)
{
    assert(t && t->armed && !t->drained && !s2idle_lock);
    t->armed = false;
    elapsed_us = when;
    t->fire(t);
}

static void fire_primary(void)
{
    fire(primary, test == EARLY ? 199999 : test == BOUNDS ? 200000 :
                  test == LATE ? 420000 : 201000);
}

static int timer_delete_sync(struct timer_list *t)
{
    assert(!s2idle_lock && s2idle_state == S2IDLE_STATE_NONE && !t->drained);
    if (test == BACKUP_RACE && t == backup)
        fire(t, 421000);
    if (test == PRIMARY_RACE && t == primary)
        fire_primary();
    if (test == KEY_RACE)
        fire(t, WAIT_US + 1000);
    if (test == PENDING_EXIT && t == backup)
        pm_system_wakeup();
    if (test == IRQ_EXIT && t == backup)
        wake_irq = 95;
    bool canceled = t->armed;
    t->armed = false;
    t->drained = true;
    drains++;
    return canceled;
}

static void timer_destroy_on_stack(struct timer_list *t)
{
    assert(t->drained && !t->armed);
    if (t == primary)
        primary = NULL;
    else {
        assert(t == backup);
        backup = NULL;
    }
    destroys++;
}

static void trace_enter(bool entering)
{
    assert(!s2idle_lock && s2idle_state == S2IDLE_STATE_NONE);
    if (entering && test == BEFORE_ENTER)
        fire_primary();
}

#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
static bool synced;
#ifdef CONFIG_SHIBA_PHOSH_TICK_TEST
enum { TIMER_CPUS = 9, TIMER_IRQ = 73 };
static int arch_timer_ppi[] = { 27, 30, TIMER_IRQ };
static unsigned int arch_timer_uses_ppi = 2;
static struct clock_event_device { int irq; } events[TIMER_CPUS], *arch_timer_evt;
static unsigned int online, samples;
static bool tick_nohz_enabled, active, change_mode, change_irq;
#define num_online_cpus() online
#define per_cpu_ptr(ptr, cpu) (&(ptr)[cpu])
#define tick_nohz_is_active() active

static unsigned int delta(unsigned int cpu)
{
    return (active ? 1U : 4500U) + cpu;
}

static unsigned int kstat_irqs_cpu(unsigned int irq, unsigned int cpu)
{
    /* Deliberately wrap the last CPU's 32-bit counter during the wait. */
    unsigned int before = cpu == TIMER_CPUS - 1 ? UINT32_MAX - 2 : cpu * 101;
    assert(irq == TIMER_IRQ && cpu < TIMER_CPUS);
    assert(samples == cpu + (synced ? TIMER_CPUS : 0));
    samples++;
    return before + (synced ? delta(cpu) : 0);
}
#endif

static void synchronize_irq(unsigned int irq)
{
    assert(!synced && irq == 55 && !primary && destroys == 1 && !s2idle_lock);
    synced = true;
#ifdef CONFIG_SHIBA_PHOSH_TICK_TEST
    if (change_mode)
        active = !active;
    if (change_irq)
        events[TIMER_CPUS - 1].irq++;
#endif
}

static void pm_wakeup_clear(unsigned int irq)
{
    assert(synced && irq == 55 && wake_irq == irq);
    wake_irq = 0;
}

static bool shiba_dpm_power_entered(void)
{
    assert(synced);
    return test != KEY_NO_ENTRY;
}
#endif

static void s2idle_wait(void)
{
    assert(s2idle_state == S2IDLE_STATE_ENTER && kicks == 1 && !waits);
    if (test >= KEY) {
        assert(primary && primary->armed && !backup);
        waits++;
        if (test >= KEY_TIMEOUT && test <= KEY_TIMER_MAX) {
            fire(primary, test == KEY_SHORT_TIMER ? WAIT_US - 1 :
                          test == KEY_LONG_TIMER ? LIMIT_US :
                          test == KEY_TIMER_MIN ? WAIT_US :
                          test == KEY_TIMER_MAX ? LIMIT_US - 1 : WAIT_US + 1000);
        } else {
            elapsed_us = test == KEY_EARLY ? 249999 : test == KEY_LATE ? WAIT_US :
                         test == KEY_LAST ? WAIT_US - 1 : 250000;
            wake_irq = test == KEY_WRONG ? 56 : 55;
            pm_system_wakeup();
            if (test == KEY_OTHER)
                pm_system_wakeup();
        }
        return;
    }
    assert(primary && backup && primary->armed && backup->armed);
    waits++;
    if (test == EXTERNAL || test == PRIMARY_RACE)
        pm_system_wakeup();
    else if (test == FALLBACK)
        fire(backup, 421000);
    else
        fire_primary();
    if (test == BOUNDS)
        elapsed_us = 419999;
    if (test == LATE_TASK)
        elapsed_us = 420000;
    if (test == BACKWARDS)
        elapsed_us = 200999;
}

#ifdef CONFIG_SHIBA_PHOSH_DOMAIN_TEST
typedef uint16_t u16;
#define __iomem
#define ARRAY_SIZE(arr) (sizeof(arr) / sizeof((arr)[0]))
static bool shiba_domain_lock;
static unsigned char pmu_window[0x10000];
static void *shiba_domain_base;
static unsigned int bitmap, reads, change_at;

static unsigned int readl(const void *address)
{
    static const size_t offset[] = {
        0x1a84, 0x1c84, 0x1d04, 0x1d84, 0x1e04, 0x2284, 0x2a84, 0x2b04
    };
    unsigned int pos = reads < 8 ? reads : 15 - reads;
    assert(shiba_domain_lock && reads < 16);
    assert(address == pmu_window + offset[pos]);
    /* Ignore reserved bits. Simulate a change during the reverse pass. */
    return 0xa5a500feU | (((bitmap >> pos) & 1U) ^ (reads++ == change_at));
}
#endif

#include "loop.h"

#ifdef CONFIG_SHIBA_PHOSH_DOMAIN_TEST
static void domain_preflight(void)
{
    assert(shiba_pmu_domains() == -ENODEV && !reads && !shiba_domain_lock);
    shiba_domain_base = pmu_window;
    for (bitmap = 0; bitmap <= 255; bitmap++) {
        for (change_at = 8; change_at <= 16; change_at++) {
            reads = 0;
            int result = shiba_pmu_domains();
            assert(!shiba_domain_lock);
            assert(result == (change_at < 16 ? -EAGAIN : (int)bitmap));
            assert(reads == (change_at < 16 ? change_at + 1 : 16));
        }
    }
    reads = 0;
    change_at = 16;
    bitmap = 0x96;
}
#endif

static void preflight(void)
{
    struct shiba_idle_report report = {};
    struct platform_s2idle_ops ops = {};

    s2idle_ops = &ops;
    assert(shiba_dpm_idle_wait(&report) == -EBUSY);
    s2idle_ops = NULL;
    s2idle_state = S2IDLE_STATE_ENTER;
    assert(shiba_dpm_idle_wait(&report) == -EBUSY && s2idle_state == S2IDLE_STATE_ENTER);
    s2idle_state = S2IDLE_STATE_NONE;
    pm_system_wakeup();
    assert(shiba_dpm_idle_wait(&report) == -EBUSY && pending == 1 && !cancels);
    pending = 0;
    wake_irq = 95;
    assert(shiba_dpm_idle_wait(&report) == -EBUSY && wake_irq == 95);
    wake_irq = 0;
    assert(!setups && !kicks && !waits && !wakes && !s2idle_lock);
}

static void run(enum scenario scenario, int expected, unsigned int fired_us)
{
    struct shiba_idle_report report = {};
    bool external = scenario == EXTERNAL || scenario == PRIMARY_RACE || scenario == PENDING_EXIT;
    bool fallback = scenario == FALLBACK || scenario == BACKUP_RACE;
    bool entered = fired_us && scenario != BEFORE_ENTER && scenario != PRIMARY_RACE;

    test = scenario;
    jiffies = 7200;
    elapsed_us = setups = drains = destroys = 0;
    kicks = waits = wakes = cancels = 0;
    assert(shiba_dpm_idle_wait(&report) == expected);
#ifdef CONFIG_SHIBA_PHOSH_DOMAIN_TEST
    assert(!reads);
#endif
    assert(!s2idle_lock && s2idle_state == S2IDLE_STATE_NONE);
    assert(setups == 2 && drains == 2 && destroys == 2 && !primary && !backup);
    assert(kicks == (test == BEFORE_ENTER ? 0U : 2U));
    assert(wakes == (test != BEFORE_ENTER));
    assert(waits == (test != BEFORE_ENTER && test != BEFORE_WAIT));
    assert(cancels == (unsigned int)!!fired_us + fallback);
    assert(pending == external && wake_irq == (test == IRQ_EXIT ? 95U : 0U));
    assert(report.entered == entered && report.fallback == fallback);
    assert(report.fired_us == fired_us && report.returned_us == elapsed_us);
    pending = wake_irq = 0;
}

#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
#ifdef CONFIG_SHIBA_PHOSH_TICK_TEST
static void timer_preflight(void)
{
    struct shiba_idle_report report = {};
    _Static_assert(SHIBA_TICK_CPUS == TIMER_CPUS, "expected one timer per CPU");
    for (unsigned int cpu = 0; cpu < TIMER_CPUS; cpu++)
        events[cpu].irq = TIMER_IRQ;
    synced = false;
    setups = kicks = waits = 0;
    online = TIMER_CPUS;
    arch_timer_evt = NULL;
    assert(shiba_dpm_power_wait(55, &report) == -EIO);
    arch_timer_evt = events;
    online--;
    assert(shiba_dpm_power_wait(55, &report) == -EIO);
    online++;
    for (int irq = -1; irq <= 0; irq++) {
        arch_timer_ppi[arch_timer_uses_ppi] = irq;
        assert(shiba_dpm_power_wait(55, &report) == -EIO);
    }
    arch_timer_ppi[arch_timer_uses_ppi] = TIMER_IRQ;
    tick_nohz_enabled = true;
    assert(shiba_dpm_power_wait(55, &report) == -EIO);
    active = true;
    tick_nohz_enabled = false;
    assert(shiba_dpm_power_wait(55, &report) == -EIO);
    tick_nohz_enabled = true;
    assert(!samples);
    events[TIMER_CPUS - 1].irq++;
    assert(shiba_dpm_power_wait(55, &report) == -EIO && samples == TIMER_CPUS - 1);
    events[TIMER_CPUS - 1].irq = TIMER_IRQ;
    assert(!setups && !kicks && !waits && !synced && !pending && !wake_irq);
}
#endif

static void power_test(enum scenario scenario, int expected)
{
    struct shiba_idle_report report = {};
    test = scenario;
    elapsed_us = setups = drains = destroys = kicks = waits = wakes = cancels = 0;
    synced = false;
#ifdef CONFIG_SHIBA_PHOSH_TICK_TEST
    active = tick_nohz_enabled;
    samples = 0;
#endif
    assert(shiba_dpm_power_wait(0, &report) == -EBUSY && !setups);
    wake_irq = 55;
    assert(shiba_dpm_power_wait(55, &report) == -EBUSY && !setups && wake_irq == 55);
    wake_irq = 0;
    assert(shiba_dpm_power_wait(55, &report) == expected);
#ifdef CONFIG_SHIBA_PHOSH_DOMAIN_TEST
    if ((test >= KEY_TIMEOUT && test <= KEY_TIMER_MAX) || test == KEY_RACE) {
        assert(report.domains_timer == (change_at < 16 ? -EAGAIN : (int)bitmap));
        assert(reads == (change_at < 16 ? change_at + 1 : 16));
    } else {
        assert(!reads && report.domains_timer == -ENODATA);
    }
    reads = 0;
#endif
    assert(synced && setups == 1 && drains == 1 && destroys == 1 && !primary && !backup);
    assert(!s2idle_lock && s2idle_state == S2IDLE_STATE_NONE && waits == 1 && kicks == 2);
    assert(wake_irq == (test == KEY_WRONG ? 56 : 0));
    assert(pending == (test == KEY_WRONG || test == KEY_OTHER));
    assert(cancels == (test == KEY_WRONG ? 0 : test == KEY_RACE ? 2 : 1));
#ifdef CONFIG_SHIBA_PHOSH_TICK_TEST
    assert(report.tickless == tick_nohz_enabled);
    if (change_mode || change_irq) {
        assert(expected == -EIO && !pending && !wake_irq && !report.returned_us);
        assert(samples == (change_mode ? TIMER_CPUS : 2 * TIMER_CPUS - 1));
        events[TIMER_CPUS - 1].irq = TIMER_IRQ;
        return;
    }
    assert(samples == 2 * TIMER_CPUS);
    for (unsigned int cpu = 0; cpu < TIMER_CPUS; cpu++)
        assert(report.timer_irqs[cpu] == delta(cpu));
#endif
    assert(report.returned_us == elapsed_us);
    if (!expected)
        assert(report.entered && report.fallback == (test >= KEY_TIMEOUT && test <= KEY_TIMER_MAX));
    pending = wake_irq = 0;
}
#endif

int main(void)
{
#ifdef CONFIG_SHIBA_PHOSH_DOMAIN_TEST
    domain_preflight();
#endif
    preflight();
    run(NORMAL, 0, 201000);
    run(BOUNDS, 0, 200000);
    run(EARLY, -EIO, 199999);
    run(LATE, -EIO, 420000);
    run(LATE_TASK, -EIO, 201000);
    run(BACKWARDS, -EIO, 201000);
    run(FALLBACK, -EIO, 0);
    run(EXTERNAL, -EIO, 0);
    run(BEFORE_ENTER, -EIO, 201000);
    run(BEFORE_WAIT, 0, 201000);
    run(BACKUP_RACE, -EIO, 201000);
    run(PRIMARY_RACE, -EIO, 201000);
    run(PENDING_EXIT, -EIO, 201000);
    run(IRQ_EXIT, -EIO, 201000);
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
#ifdef CONFIG_SHIBA_PHOSH_TICK_TEST
    timer_preflight();
#ifdef CONFIG_SHIBA_PHOSH_DOMAIN_TEST
    /* The timer must still wake the task when its PMU read fails. */
    change_at = 10;
    power_test(KEY_TIMEOUT, 0);
    change_at = 16;
#endif
    change_mode = true;
    power_test(KEY, -EIO);
    change_mode = false;
    change_irq = true;
    power_test(KEY_TIMEOUT, -EIO);
    change_irq = false;
    tick_nohz_enabled = false;
    power_test(KEY_TIMEOUT, 0);
    power_test(KEY, 0);
    tick_nohz_enabled = true;
#endif
    power_test(KEY_TIMEOUT, 0);
    power_test(KEY_TIMER_MIN, 0);
    power_test(KEY_TIMER_MAX, 0);
    power_test(KEY, 0);
    power_test(KEY_LAST, 0);
    power_test(KEY_EARLY, -EIO);
    power_test(KEY_LATE, -EIO);
    power_test(KEY_NO_ENTRY, -EIO);
    power_test(KEY_SHORT_TIMER, -EIO);
    power_test(KEY_LONG_TIMER, -EIO);
    power_test(KEY_RACE, -EIO);
    power_test(KEY_WRONG, -EIO);
    power_test(KEY_OTHER, -EIO);
#endif
    run(NORMAL, 0, 201000);
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("--power-wake", action="store_true")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-DCONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST=1", "-fsanitize=undefined",
             "-fno-sanitize-recover=undefined"]
    if args.power_wake:
        flags.append("-DCONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=1")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        source = extract(args.kernel, args.power_wake)
        (work / "loop.h").write_text(source)
        binary = work / "model"
        modes = [["-DEXPECTED_WAIT_MS=7000", "-DEXPECTED_MARGIN_MS=500"]]
        if args.power_wake and "CONFIG_SHIBA_PHOSH_METER_TEST" in source:
            meter = "-DCONFIG_SHIBA_PHOSH_METER_TEST"
            modes.append([meter, "-DEXPECTED_WAIT_MS=10000", "-DEXPECTED_MARGIN_MS=500"])
            if "CONFIG_SHIBA_PHOSH_METER_LONG_TEST" in source:
                modes.append([meter, "-DCONFIG_SHIBA_PHOSH_METER_LONG_TEST",
                              "-DEXPECTED_WAIT_MS=18000", "-DEXPECTED_MARGIN_MS=2500"])
                if "CONFIG_SHIBA_PHOSH_TICK_TEST" in source:
                    modes.append([*modes[-1], "-DCONFIG_SHIBA_PHOSH_TICK_TEST"])
                    if "CONFIG_SHIBA_PHOSH_DOMAIN_TEST" in source:
                        modes.append([*modes[-1], "-DCONFIG_SHIBA_PHOSH_DOMAIN_TEST"])
        for mode in modes:
            subprocess.run([*cc, *flags, *mode, "-I", work, "-x", "c", "-", "-o", binary],
                           input=MODEL, text=True, check=True)
            subprocess.run([binary], check=True, timeout=15)
    print("Phosh idle loop: timer wakes, entry races and cleanup passed")


if __name__ == "__main__":
    main()
