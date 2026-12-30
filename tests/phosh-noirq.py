#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the Shiba noirq checks with host-only IRQs and a synthetic TCPM device."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile


def extract(kernel, path, name):
    source = (kernel / path).read_text()
    start = source.index(f"\nint {name}(")
    guard = source.rindex("#ifdef CONFIG_SHIBA_PHOSH_NOIRQ_TEST", 0, start)
    end = source.index("\n}", start) + 2
    assert "#endif" not in source[guard:start] and source[end:].startswith("\n#endif")
    return source[start:end] + "\n"


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <string.h>

/* Include an unnamed line and one already-disabled unrelated IRQ. */
enum { USB, UFS, ALERT, UNNAMED, OTHER, COUNTED, EMPTY = COUNTED,
       CHAINED, NO_SUSPEND, NESTED, TOTAL };
enum { IRQS_SUSPENDED = 8 };
struct irqaction { const char *name; };
struct irq_data { bool wake, armed, disabled; };
struct irq_desc {
    struct irq_data irq_data;
    struct irqaction *action;
    bool lock, nested, chained;
    int no_suspend_depth, istate, depth;
};
static struct irq_desc lines[TOTAL];
#define for_each_irq_desc(i, d) for ((i) = 0; (i) < TOTAL && ((d) = &lines[i]); (i)++)
#define irq_settings_is_nested_thread(d) ((d)->nested)
#define irq_desc_is_chained(d) ((d)->chained)
#define irqd_is_wakeup_set(d) ((d)->wake)
#define irqd_is_wakeup_armed(d) ((d)->armed)
#define irqd_irq_disabled(d) ((d)->disabled)

static bool *acquire(bool *lock)
{
    assert(!*lock);
    *lock = true;
    return lock;
}

static void release(bool **lock)
{
    assert(**lock);
    **lock = false;
}
#define guard(kind) bool *held __attribute__((cleanup(release))) = acquire

enum phase { ATTACH_NEW, ATTACH_ARMED, ATTACH_MANAGING, ATTACH_ERROR };
struct shiba_attach {
    enum phase phase;
    int irq, irq_calls, io_errors;
    bool lock, irq_enabled, irq_faulted, stopping;
    void *tcpci;
};
static struct shiba_attach port = { .phase = ATTACH_ARMED, .irq = ALERT, .irq_enabled = true };
static struct device { int refs; } device;
static struct { int driver; } shiba_tcpm_driver;
static bool present;
static int disables, enables;

static struct device *driver_find_next_device(int *driver, struct device *prev)
{
    assert(driver == &shiba_tcpm_driver.driver && !prev && !device.refs);
    if (!present)
        return NULL;
    device.refs++;
    return &device;
}

#define dev_get_drvdata(dev) (assert((dev) == &device && device.refs == 1), &port)

static void put_device(struct device *dev)
{
    assert(dev == &device && device.refs == 1 && !lines[ALERT].depth && !port.lock);
    device.refs--;
}

static void disable_irq(int irq)
{
    assert(irq == ALERT && device.refs == 1 && !port.lock && !lines[irq].depth);
    lines[irq].depth++;
    lines[irq].irq_data.disabled = true;
    disables++;
}

static void enable_irq(int irq)
{
    assert(irq == ALERT && device.refs == 1 && !port.lock && lines[irq].depth == 1);
    lines[irq].depth--;
    lines[irq].irq_data.disabled = false;
    enables++;
}

static void mutex_lock(bool *lock)
{
    assert(lock == &port.lock && lines[ALERT].depth == 1);
    acquire(lock);
}
static void mutex_unlock(bool *lock) { release(&lock); }

#include "driver.h"

static void balanced(void)
{
    assert(!device.refs && !port.lock && enables == disables);
    assert(!lines[ALERT].depth && !lines[ALERT].irq_data.disabled);
    assert(shiba_tcpm_quiesce(false) == -ENODEV);
}

static void test_tcpm(void)
{
    assert(shiba_tcpm_quiesce(true) == -ENODEV);
    balanced();
    present = true;
    /* Each condition can be bad at entry or change while held. Both paths
     * must return the reference and undo exactly one disable.
     */
#define REJECT(field, value) do { \
    __auto_type saved = port.field; \
    int before = disables; \
    port.field = (value); \
    assert(shiba_tcpm_quiesce(true) == -EBUSY && disables == before + 1); \
    balanced(); \
    port.field = saved; \
    assert(!shiba_tcpm_quiesce(true)); \
    port.field = (value); \
    assert(shiba_tcpm_quiesce(false) == -EBUSY && disables == before + 2); \
    balanced(); \
    port.field = saved; \
} while (0)
    REJECT(phase, ATTACH_NEW);
    REJECT(phase, ATTACH_MANAGING);
    REJECT(phase, ATTACH_ERROR);
    REJECT(tcpci, &device);
    REJECT(stopping, true);
    REJECT(irq_enabled, false);
    REJECT(irq_faulted, true);
    REJECT(irq_calls, 1);
    REJECT(io_errors, 1);
#undef REJECT
}

static void check(bool masked, int expected)
{
    assert(shiba_dpm_irqs(masked) == expected);
    for (int i = 0; i < TOTAL; i++)
        assert(!lines[i].lock);
}

static void test_irqs(bool masked)
{
    check(masked, COUNTED);
    for (int i = 0; i < COUNTED; i++) {
        struct irq_desc *d = &lines[i];
        struct irq_desc saved = *d;
#define REJECT(field, value, err) do { \
    d->field = (value); \
    check(masked, err); \
    *d = saved; \
} while (0)
        REJECT(irq_data.wake, true, -EBUSY);
        REJECT(irq_data.armed, true, -EBUSY);
        REJECT(istate, d->istate ^ IRQS_SUSPENDED, -EBUSY);
        if (masked)
            REJECT(irq_data.disabled, false, -EBUSY);
        if (i > ALERT)
            continue;
        REJECT(action, NULL, -EIO);
        REJECT(action, lines[UNNAMED].action, -EIO);
        REJECT(action, lines[OTHER].action, -EIO);
        REJECT(nested, true, -EIO);
        REJECT(chained, true, -EIO);
        REJECT(no_suspend_depth, 1, -EIO);
        REJECT(depth, d->depth + 1, -EIO);
        if (!masked)
            REJECT(irq_data.disabled, !d->irq_data.disabled, -EIO);
        if (!masked && (i == USB || i == UFS)) {
            d->depth = 1;
            REJECT(irq_data.disabled, true, -EIO);
        }
#undef REJECT
    }
    check(masked, COUNTED);
}

int main(void)
{
    struct irqaction actions[TOTAL] = {
        [USB] = { "dwc3" }, [UFS] = { "ufshcd" },
        [ALERT] = { "shiba-max77759-alert" }, [OTHER] = { "unrelated" },
    };
    for (int i = 0; i < TOTAL; i++) {
        lines[i].action = i == EMPTY ? NULL : &actions[i];
        lines[i].irq_data.wake = i >= COUNTED; /* Skipped descriptors are ineligible. */
        lines[i].istate = 1;
    }
    lines[CHAINED].chained = lines[NESTED].nested = true;
    lines[NO_SUSPEND].no_suspend_depth = 1;
    lines[OTHER].depth = 1;
    lines[OTHER].irq_data.disabled = true;
    test_tcpm();
    check(false, -EIO); /* Alert not drained yet. */
    assert(!shiba_tcpm_quiesce(true));
    assert(shiba_tcpm_quiesce(true) == -EBUSY);
    assert(device.refs == 1 && disables == enables + 1);
    test_irqs(false);
    for (int i = 0; i < COUNTED; i++) {
        lines[i].depth++;
        lines[i].irq_data.disabled = true;
        lines[i].istate |= IRQS_SUSPENDED;
    }
    test_irqs(true);
    for (int i = 0; i < COUNTED; i++) {
        lines[i].irq_data.disabled = --lines[i].depth != 0;
        lines[i].istate &= ~IRQS_SUSPENDED;
    }
    check(false, COUNTED);
    assert(!shiba_tcpm_quiesce(false));
    balanced();
    check(false, -EIO);
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "driver.h").write_text(
            extract(args.kernel, "kernel/irq/pm.c", "shiba_dpm_irqs") +
            extract(args.kernel, "drivers/soc/samsung/shiba-tcpm.c", "shiba_tcpm_quiesce"))
        binary = work / "model"
        subprocess.run([*cc, *flags, "-I", work, "-x", "c", "-", "-o", binary],
                       input=MODEL, text=True, check=True)
        subprocess.run([binary], check=True, timeout=15)
    print("Phosh noirq: IRQ inventory, wake guards and TCPM hold/release passed")


if __name__ == "__main__":
    main()
