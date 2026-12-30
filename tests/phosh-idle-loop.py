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


def extract(kernel):
    source = (kernel / "kernel/power/suspend.c").read_text()
    header = (kernel / "include/linux/soc/samsung/shiba-noirq.h").read_text()

    def structure(text, name):
        start = text.index("struct " + name + " {")
        return text[start:text.index("\n};", start) + 3] + "\n"

    def body(signature):
        start = source.index("\n" + signature + "(")
        return source[start:source.index("\n}", start) + 2] + "\n"

    code = structure(header, "shiba_idle_report") + structure(source, "shiba_idle_probe")
    return code + "".join(body(name) for name in (
        "static void s2idle_begin", "static void s2idle_enter",
        "static void s2idle_loop", "void s2idle_wake", "static void shiba_idle_fire",
        "static void shiba_idle_fallback", "int shiba_dpm_idle_wait"))


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint64_t u64;
enum scenario { NORMAL, BOUNDS, EARLY, LATE, LATE_TASK, FALLBACK, EXTERNAL,
                BEFORE_ENTER, BEFORE_WAIT, BACKUP_RACE, PRIMARY_RACE, BACKWARDS,
                PENDING_EXIT, IRQ_EXIT };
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
    if (expires == jiffies + 201) {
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

static void s2idle_wait(void)
{
    assert(s2idle_state == S2IDLE_STATE_ENTER && kicks == 1 && !waits);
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

#include "loop.h"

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

int main(void)
{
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
    run(NORMAL, 0, 201000);
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-DCONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST=1", "-fsanitize=undefined",
             "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "loop.h").write_text(extract(args.kernel))
        binary = work / "model"
        subprocess.run([*cc, *flags, "-I", work, "-x", "c", "-", "-o", binary],
                       input=MODEL, text=True, check=True)
        subprocess.run([binary], check=True, timeout=15)
    print("Phosh idle loop: timer wakes, entry races and cleanup passed")


if __name__ == "__main__":
    main()
