#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the real Shiba RAM Power wake callbacks with host-side IRQ and timer fixtures."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

linux = Path(sys.argv[1])
pm = (linux / 'drivers/soc/samsung/shiba-ram-s2idle.c').read_text()
wdt = (linux / 'drivers/watchdog/s3c2410_wdt.c').read_text()
irq = (linux / 'drivers/pinctrl/samsung/pinctrl-exynos.c').read_text()
keys = (linux / 'drivers/input/keyboard/gpio_keys.c').read_text()

def fn(src, name):
    m = re.search(r'^(?:static )?(?:bool|int|void) ' + name + r'\(.*?^\}', src, re.S | re.M)
    assert m, name
    return m.group() + '\n'

handler = fn(irq, 'exynos_irq_eint0_15')
assert handler.index('shiba_ram_key_edge(') < handler.index('generic_handle_domain_irq(')
assert 'button->code != KEY_POWER' in keys and 'button->wakeup_event_action = EV_ACT_ANY' in keys
assert '!strcmp(bank->name, "gpa4")' in handler
assert '.irq_set_wake = zuma_ram_key_wake,' in irq
source = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

typedef unsigned long long u64;
struct task_struct { unsigned int pid; };
static struct task_struct pid1 = {1}, other = {2}, *current = &pid1;
struct timer_list { unsigned int expires; };
struct samsung_pin_bank { const char *name; unsigned int mask; };
struct irq_data { unsigned int irq, hwirq; struct samsung_pin_bank *bank; bool wake; };
struct watchdog_device { unsigned int timeout, left; bool active, running; };
struct s3c2410_wdt { struct watchdog_device wdt_device; };
static struct samsung_pin_bank keybank = { "gpa4", 3 };
static struct irq_data irq1 = { 17, 0, &keybank, true };
static struct s3c2410_wdt cl0 = { { 60, 59, true, true } };
static u64 now;
static unsigned int wakeline, s2idle_state, pm_suspend_target_state = 1;
#define CONFIG_SHIBA_RAM_KEY_WAKE 1
#define CONFIG_SHIBA_RAM_SIDE_KEYS 1
#define CONFIG_SHIBA_RAM_WLAN_COMPARE 0
#ifndef CONFIG_SHIBA_RAM_SPI_HOST
#define CONFIG_SHIBA_RAM_SPI_HOST 0
#endif
#define IS_ENABLED(x) (x)
#define PM_SUSPEND_TO_IDLE 1
#define S2IDLE_STATE_ENTER 1
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v,x) ((v) = (x))
#define NSEC_PER_MSEC 1000000ULL
#define NSEC_PER_SEC 1000000000ULL
#define ktime_get_boottime_ns() (now)
#define ktime_get_boottime_seconds() (now / NSEC_PER_SEC)
#define pm_wakeup_irq() (wakeline)
#define irq_get_irq_data(i) ((i) == irq1.irq ? &irq1 : NULL)
#define irqd_is_wakeup_armed(d) ((d)->wake)
#define irq_data_get_irq_chip_data(d) ((d)->bank)
#define shiba_ram_key_mask(bank) ((bank)->mask)
#define BIT(n) (1u << (n))
#define pm_system_wakeup() do {} while (0)
#define cmpxchg(p,x,y) do { if (*(p) == (x)) *(p) = (y); } while (0)
#define mod_timer(t,m) ((t)->expires = (m))
#define timer_delete_sync(t) ((t)->expires = 0)
#define msecs_to_jiffies(t) (t)
#define jiffies 0
#define div_u64(x,y) ((x)/(y))
#define pr_info(...) printf(__VA_ARGS__)
#define dev_info(...) do {} while (0)
#define watchdog_active(w) ((w)->active)
#define watchdog_hw_running(w) ((w)->running)
#define s3c2410wdt_zuma_timeleft(w) ((w)->left)
"""
source += pm[pm.index('#define WAKE_MS'):pm.index('/* The core watchdog')]
source += pm[pm.index('#define POWER_MS'):pm.index('static u64 edge_ns;')] + 'static u64 edge_ns;\n'
if 'static bool ram_power_attempt(' in pm:
    source += fn(pm, 'ram_power_attempt')
for cb in ('shiba_ram_s2idle_active', 'ram_window_open', 'shiba_ram_key_set_wake',
           'shiba_ram_key_resume', 'shiba_ram_key_edge', 'ram_key_prepare_late',
           'wake_timeout', 'ram_begin', 'ram_check', 'ram_end'):
    source += fn(pm, cb)
source += fn(irq, 'zuma_ram_key_wake') + fn(wdt, 's3c2410wdt_zuma_sleep')
# The display tests compile the same suspend, wake IRQ and watchdog callbacks.
callbacks = source
checks = r"""
int main(int argc, char **argv)
{
    assert(argc == 2);
    const char *scenario = argv[1];
#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE
    now = 250 * NSEC_PER_SEC;
#else
    now = 230 * NSEC_PER_SEC;
#endif
    assert(!ram_window_open());
    --now;
    assert(ram_window_open());
    now = 12 * NSEC_PER_SEC;
    assert(ram_begin() == -EBUSY);
    --now;
    current = &other;
    assert(ram_begin() == -EBUSY);
    current = &pid1;
    assert(!ram_begin());
    assert(!ram_key_prepare_late());
    assert(zuma_ram_key_wake(&irq1, true) == -EBUSY);
    cl0.wdt_device.left = 54;
    assert(s3c2410wdt_zuma_sleep(&cl0, false) == -ETIME);
    cl0.wdt_device.left = 55;
    assert(!s3c2410wdt_zuma_sleep(&cl0, false));
    ram_check();
    assert(wake_timer.expires == 2000);
    s2idle_state = S2IDLE_STATE_ENTER;
    now += 2000 * NSEC_PER_MSEC;
    wake_timeout(&wake_timer);
    s2idle_state = 0;
    cl0.wdt_device.left = 44;
    assert(s3c2410wdt_zuma_sleep(&cl0, true) == -ETIME);
    cl0.wdt_device.left = 45;
    assert(!s3c2410wdt_zuma_sleep(&cl0, true));
    if (!strcmp(scenario, "wrong-control"))
        wakeline = irq1.irq;
    ram_end();
    if (wakeline) {
        assert(!wakes && ram_begin() == -EBUSY);
        return 0;
    }
    assert(wakes == 1 && !armed && !wake_timer.expires);
    assert(zuma_ram_key_wake(&irq1, true) == -EBUSY);
    now = 200 * NSEC_PER_SEC;
    assert(ram_begin() == -EBUSY);
    --now;
    assert(!ram_begin());
    assert(s3c2410wdt_zuma_sleep(&cl0, false) == -ETIME);
    cl0.wdt_device.left = 61;
    assert(s3c2410wdt_zuma_sleep(&cl0, false) == -ETIME);
    cl0.wdt_device.left = 59;
    assert(!s3c2410wdt_zuma_sleep(&cl0, false));
    cl0.wdt_device.running = false;
    assert(s3c2410wdt_zuma_sleep(&cl0, false) == -EBUSY);
    cl0.wdt_device.running = true;
    assert(ram_key_prepare_late() == -ENXIO);
    irq1.hwirq = 1;
    assert(zuma_ram_key_wake(&irq1, true) == -EINVAL);
    irq1.hwirq = 0;
    keybank.name = "gpa5";
    assert(zuma_ram_key_wake(&irq1, true) == -EINVAL);
    keybank.name = "gpn0";
    assert(zuma_ram_key_wake(&irq1, true) == -EINVAL);
    assert(zuma_ram_key_wake(&irq1, false) == -EINVAL && !key_irq);
    keybank.name = "gpa4";
    keybank.mask = 0;
    assert(zuma_ram_key_wake(&irq1, true) == -EINVAL);
    keybank.mask = 3;
    assert(shiba_ram_key_set_wake(0, true) == -EINVAL);
    assert(!zuma_ram_key_wake(&irq1, true));
    assert(zuma_ram_key_wake(&irq1, true) == -EBUSY);
    assert(shiba_ram_key_set_wake(12, false) == -EINVAL);
    irq1.wake = false;
    assert(ram_key_prepare_late() == -EBUSY);
    irq1.wake = true;
    assert(!ram_key_prepare_late());
    ram_check();
    assert(wake_timer.expires == 22000 && attempts == 2);
    now += NSEC_PER_SEC;
    ram_check();
    assert(start_ns == now - NSEC_PER_SEC && attempts == 2);
    shiba_ram_key_edge(irq1.irq);
    assert(!edge_ns);
    s2idle_state = S2IDLE_STATE_ENTER;
    shiba_ram_key_edge(12);
    assert(!edge_ns);
    irq1.wake = false;
    shiba_ram_key_edge(irq1.irq);
    assert(!edge_ns);
    irq1.wake = true;
    wakeline = irq1.irq;
    bool fallback = !strcmp(scenario, "fallback");
    if (!strcmp(scenario, "late") || fallback)
        now = start_ns + 22000 * NSEC_PER_MSEC;
    if (strcmp(scenario, "early") && !fallback) {
        shiba_ram_key_edge(irq1.irq);
        ++now;
        shiba_ram_key_edge(irq1.irq);
        assert(edge_ns == now - 1);
    }
    if (!strcmp(scenario, "wrong-irq"))
        wakeline = 12;
    if (fallback || !strcmp(scenario, "collision")) {
        now = start_ns + 22500 * NSEC_PER_MSEC;
        wake_timeout(&wake_timer);
    }
    s2idle_state = 0;
    if (strcmp(scenario, "not-disarmed"))
        assert(!zuma_ram_key_wake(&irq1, false));
    cl0.wdt_device.left = 29;
    assert(s3c2410wdt_zuma_sleep(&cl0, true) == -ETIME);
    cl0.wdt_device.left = 30;
    assert(!s3c2410wdt_zuma_sleep(&cl0, true));
    ram_end();
    if (!strcmp(scenario, "ok"))
        assert(wakes == 2 && matched_irq == irq1.irq);
    else
        assert(wakes == 1 && !matched_irq);
    assert(!armed && !owner && !wake_timer.expires && ram_begin() == -EBUSY);
    return 0;
}
"""


def run(program, cases):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        (work / 'check.c').write_text(program)
        subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-fsanitize=undefined', '-fno-sanitize-recover=all',
                        work / 'check.c', '-o', work / 'check'], check=True)
        for case in cases:
            print(case, flush=True)
            subprocess.run([work / 'check', case], timeout=5, check=True)


if __name__ == '__main__':
    cases = ['ok', 'wrong-control', 'early', 'late', 'wrong-irq', 'not-disarmed', 'fallback', 'collision']
    run(callbacks + checks, cases)
    print('PASS', len(cases), 'Power wake callback fixtures')
    if 'CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE' in pm:
        combined = ('#define CONFIG_SHIBA_RAM_SPI_HOST 1\n#define CONFIG_SHIBA_RAM_TOUCH_IRQ 1\n'
                    '#define CONFIG_SHIBA_RAM_TOUCH_INPUT 1\n#define CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE 1\n')
        run(combined + callbacks + checks, cases)
        print('PASS', len(cases), 'Power wake callback fixtures with Goodix bound')
    if 'CONFIG_SHIBA_RAM_TOUCH_IRQ' in pm:
        run('#define CONFIG_SHIBA_RAM_SPI_HOST 1\n#define CONFIG_SHIBA_RAM_TOUCH_IRQ 1\n'
            + callbacks + r"""
int main(void)
{
    keybank.name = "gpn0";
    keybank.mask = BIT(0);
    now = 52 * NSEC_PER_SEC;
    assert(!ram_window_open());
    --now;
    assert(ram_window_open());
    now = NSEC_PER_SEC;
    current = &other;
    assert(ram_begin() == -EBUSY);
    current = &pid1;
    for (int i = 0; i < 2; ++i) {
        assert(!ram_begin());
        assert(zuma_ram_key_wake(&irq1, true) == -EINVAL);
        assert(!key_enabled && !key_irq && !ram_key_prepare_late());
        assert(!shiba_ram_key_resume());
        assert(!s3c2410wdt_zuma_sleep(&cl0, false));
        ram_check();
        now += 2 * NSEC_PER_SEC;
        s2idle_state = S2IDLE_STATE_ENTER;
        wake_timeout(&wake_timer);
        s2idle_state = 0;
        ram_end();
    }
    assert(wakes == 2 && !owner && !armed && !matched_irq);
}
""", ['gpn0-runtime-only'])
        print('PASS GPN0 denied wake across both timer cycles.')
