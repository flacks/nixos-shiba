#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the Phosh Power child and IRQ PM transitions with host-only descriptors."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile


def extract(kernel):
    pm = (kernel / "kernel/irq/pm.c").read_text()
    pins = (kernel / "drivers/pinctrl/samsung/pinctrl-exynos.c").read_text()
    start = pm.index("#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST")
    end = pm.index("\n}", pm.index("void irq_pm_handle_wakeup(", start)) + 2
    irq = pm[start:end]
    for signature in ("int shiba_dpm_irqs(", "static bool suspend_device_irq(",
                      "static void resume_irq("):
        pos = pm.index(signature)
        irq += "\n" + pm[pos:pm.index("\n}", pos) + 2]
    chip = pins[pins.index("static const struct exynos_irq_chip zuma_irq_chip "):]
    assert ".irq_set_wake = zuma_phosh_power_wake," in chip[:chip.index("\n};")]
    pos = pins.index("static int zuma_phosh_power_wake(")
    return pins[pos:pins.index("\n}", pos) + 2] + "\n" + irq


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <string.h>

enum { USB, UFS, ALERT, KEY, DUP, TOTAL };
enum { EINT_TYPE_WKUP = 2, IRQ_TYPE_EDGE_BOTH = 3, S2IDLE_STATE_ENTER = 1 };
enum { IRQS_SUSPENDED = 4, IRQS_PENDING = 8 };
enum { IRQCHIP_ENABLE_WAKEUP_ON_SUSPEND = 1, IRQCHIP_MASK_ON_SUSPEND = 2 };
struct device { const char *name, *of_node; };
struct samsung_pinctrl_drv_data { struct device *dev; };
struct samsung_pin_bank {
    struct samsung_pinctrl_drv_data *drvdata;
    const char *name;
    int nr_pins, eint_type;
};
struct irq_chip { const char *name; unsigned long flags; };
struct irq_data {
    unsigned int irq, hwirq, type;
    bool wake, armed, disabled, enabled;
};
struct irqaction { const char *name; };
struct irq_desc {
    struct irq_data irq_data;
    struct irq_chip *chip;
    struct irqaction *action;
    unsigned int nr_actions, no_suspend_depth, wake_depth, force_resume_depth, depth, istate;
    bool nested, chained, lock;
};
static struct device dev = { "154d0000.pinctrl", "google,zuma-pinctrl" };
static struct samsung_pinctrl_drv_data driver = { &dev };
static struct samsung_pin_bank pins = { &driver, "gpa4", 2, EINT_TYPE_WKUP };
static struct irq_desc lines[TOTAL];
static struct irq_desc *key = &lines[KEY];
static unsigned int s2idle_state, wake;
static const bool system_transition_mutex = true;
#define lockdep_assert_held(p) assert(*(p))
#define irq_data_get_irq_chip_data(d) (&pins)
#define dev_name(dev) ((dev)->name)
#define of_device_is_compatible(node, compat) (!strcmp(node, compat))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define for_each_irq_desc(i, d) for ((i) = 0; (i) < TOTAL && ((d) = &lines[i]); (i)++)
#define irq_to_desc(i) (&lines[i])
#define irq_desc_get_chip(d) ((d)->chip)
#define irq_desc_get_irq(d) ((d)->irq_data.irq)
#define irq_settings_is_nested_thread(d) ((d)->nested)
#define irq_desc_is_chained(d) ((d)->chained)
#define irqd_is_wakeup_set(d) ((d)->wake)
#define irqd_is_wakeup_armed(d) ((d)->armed)
#define irqd_irq_disabled(d) ((d)->disabled)
#define irqd_get_trigger_type(d) ((d)->type)
#define irqd_is_enabled_on_suspend(d) ((d)->enabled)
#define IRQD_IRQ_ENABLED_ON_SUSPEND enabled
#define IRQD_WAKEUP_ARMED armed
#define irqd_set(d, f) ((d)->f = true)
#define irqd_clear(d, f) ((d)->f = false)
#define irq_disable(d) ((d)->irq_data.disabled = true)
#define __disable_irq(d) ((d)->depth++, irq_disable(d))
#define __enable_irq(d) ((d)->irq_data.disabled = --(d)->depth > 0)
#define mask_irq(d) assert(0)
#define irq_state_set_disabled(d) assert(0)
#define irq_state_set_masked(d) assert(0)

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

static void pm_system_irq_wakeup(unsigned int irq)
{
    assert(!wake && irq == KEY && key->lock && !key->irq_data.armed);
    wake = irq;
}

static int enable_irq_wake(unsigned int irq);
static int disable_irq_wake(unsigned int irq);
#include "power.h"

static int enable_irq_wake(unsigned int irq)
{
    assert(irq == KEY && !key->lock && !key->wake_depth);
    int ret = zuma_phosh_power_wake(&key->irq_data, 1);
    if (!ret) {
        key->wake_depth++;
        key->irq_data.wake = true;
    }
    return ret;
}

static int disable_irq_wake(unsigned int irq)
{
    assert(irq == KEY && !key->lock && key->wake_depth == 1);
    int ret = zuma_phosh_power_wake(&key->irq_data, 0);
    if (!ret) {
        key->wake_depth--;
        key->irq_data.wake = false;
    }
    return ret;
}

#define BAD(field, value, op) do { \
    __auto_type orig = (field); \
    (field) = (value); \
    assert((op) < 0); \
    (field) = orig; \
} while (0)

static void reject(void)
{
#define REJECT(field, value) BAD(field, value, shiba_dpm_power_arm())
    REJECT(key->chip->name, "gpa6");
    REJECT(key->irq_data.hwirq, 1);
    REJECT(key->irq_data.type, 1);
    REJECT(key->action->name, "Volume");
    REJECT(key->action, NULL);
    REJECT(key->nr_actions, 2);
    REJECT(key->nested, true);
    REJECT(key->chained, true);
    REJECT(key->no_suspend_depth, 1);
    REJECT(key->wake_depth, 1);
    REJECT(key->depth, 1);
    REJECT(key->istate, IRQS_SUSPENDED);
    REJECT(key->irq_data.wake, true);
    REJECT(key->irq_data.armed, true);
    REJECT(key->irq_data.disabled, true);
    REJECT(lines[DUP], *key);
    REJECT(dev.name, "15060000.pinctrl");
    REJECT(dev.of_node, "foreign");
    REJECT(pins.nr_pins, 3);
    REJECT(pins.name, "gpa6");
    REJECT(pins.eint_type, 0);
    BAD(key->irq_data.hwirq, 1, zuma_phosh_power_wake(&key->irq_data, 1));
    assert(!key->wake_depth && !shiba_power_irq);
    assert(shiba_dpm_power_disarm() < 0);
}

static void run(bool press, bool entered)
{
    assert(shiba_dpm_power_arm() == KEY);
    assert(shiba_dpm_power_arm() < 0);
    assert(shiba_dpm_irqs(false) == 3 && !shiba_dpm_power_entered());
    for (int i = 0; i <= KEY; i++)
        assert(suspend_device_irq(&lines[i]));
    assert(key->irq_data.armed && !key->depth && shiba_dpm_irqs(true) == 3);
    BAD(lines[USB].irq_data.wake, true, shiba_dpm_irqs(true));
    BAD(key->irq_data.wake, false, shiba_dpm_irqs(true));
    BAD(key->irq_data.armed, false, shiba_dpm_irqs(true));
    BAD(key->depth, 1, shiba_dpm_irqs(true));
    BAD(key->irq_data.disabled, true, shiba_dpm_irqs(true));
    BAD(key->wake_depth, 2, shiba_dpm_irqs(true));
    BAD(key->action, NULL, shiba_dpm_irqs(true));
    BAD(key->irq_data.hwirq, 1, shiba_dpm_irqs(true));
    if (press) {
        s2idle_state = entered ? S2IDLE_STATE_ENTER : 0;
        key->lock = true;
        irq_pm_handle_wakeup(key);
        key->lock = false;
        s2idle_state = 0;
        assert(wake == KEY && key->depth == 1 && !key->irq_data.armed);
        assert(shiba_dpm_irqs(true) == 3);
        BAD(key->irq_data.armed, true, shiba_dpm_irqs(true));
        BAD(key->depth, 0, shiba_dpm_irqs(true));
        BAD(key->irq_data.disabled, false, shiba_dpm_irqs(true));
    }
    assert(shiba_dpm_power_entered() == (press && entered));
    for (int i = 0; i <= KEY; i++)
        resume_irq(&lines[i]);
    assert(shiba_dpm_irqs(false) == 3);
    assert(!shiba_dpm_power_disarm());
    assert(!key->irq_data.armed && !key->irq_data.wake && !key->wake_depth);
    assert(!key->depth && !key->irq_data.disabled && lines[ALERT].depth == 1);
    for (int i = 0; i < TOTAL; i++)
        assert(!lines[i].lock);
    wake = 0;
    key->istate = 0;
}

int main(void)
{
    struct irqaction actions[] = {
        {"dwc3"}, {"ufshcd"}, {"shiba-max77759-alert"}, {"gpio-keys: KEY_POWER"}
    };
    struct irq_chip chip = { .name = "gpa4" };
    for (int i = 0; i <= KEY; i++) {
        lines[i].action = &actions[i];
        lines[i].chip = &chip;
        lines[i].nr_actions = 1;
        lines[i].irq_data.irq = i;
    }
    lines[ALERT].depth = 1;
    lines[ALERT].irq_data.disabled = true;
    key->irq_data.type = IRQ_TYPE_EDGE_BOTH;
    reject();
    run(true, true);
    run(true, false);
    run(false, true);
    run(true, true);
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-Wno-sign-compare", "-fsanitize=undefined",
             "-fno-sanitize-recover=undefined",
             "-DCONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=1"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "power.h").write_text(extract(args.kernel))
        binary = work / "model"
        subprocess.run([*cc, *flags, "-I", work, "-x", "c", "-", "-o", binary],
                       input=MODEL, text=True, check=True)
        subprocess.run([binary], check=True, timeout=15)
    print("Phosh Power IRQ routing, arm, early and idle edges, timeout and disarm passed")


if __name__ == "__main__":
    main()
