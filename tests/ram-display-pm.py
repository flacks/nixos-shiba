#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the RAM display guards with the actual suspend and Power IRQ callbacks."""
from pathlib import Path
import runpy
import sys


irq = runpy.run_path(str(Path(__file__).with_name('ram-power-irq.py')))
dsim = (Path(sys.argv[1]) / 'drivers/soc/samsung/shiba-dsim-brightness.c').read_text()
source = r"""
#define CONFIG_SHIBA_RAM_DISPLAY 1
#define pr_warn(...) printf(__VA_ARGS__)
#define pr_err(...) printf(__VA_ARGS__)
int shiba_ram_display_blank(void);
int shiba_ram_display_restore(void);
""" + irq['callbacks']

# Keep the panel transport mock below the driver's brightness readback checks.
# The independent shiba-dsim-brightness.py model covers the FIFO protocol.
source += r"""
#include <stdint.h>
typedef uint16_t u16;
struct mutex { bool held; };
static struct mutex *take(struct mutex *lock)
{
    assert(!lock->held);
    lock->held = true;
    return lock;
}
static void release(struct mutex **lock)
{
    assert((*lock)->held);
    (*lock)->held = false;
}
#define guard(type) struct type *held __attribute__((cleanup(release))) = take
#define __iomem
#define __MUTEX_INITIALIZER(x) {0}
"""
source += dsim[dsim.index('#define SHORELINE_NORMAL_MIN'):dsim.index('static int shiba_dsim_ready')]
source += dsim[dsim.index('struct shiba_dsim {'):dsim.index('static int shiba_dsim_brightness_read')]
state = dsim.index('static struct shiba_dsim shiba_dsim =')
source += dsim[state:dsim.index('#ifdef CONFIG_SHIBA_RAM_DISPLAY', state)]
source += r"""

static const char *scenario;
#define IS(name) (!strcmp(scenario, (name)))
static u16 level, original;
static unsigned int reads, writes;
static bool injected;

static int shiba_dsim_get_dbv(void *base, void *dphy, u16 *value)
{
    assert(base && dphy && shiba_dsim.lock.held);
    ++reads;
    if ((IS("read-error") && reads == 1) ||
        (IS("blank-read-error") && reads == 2) ||
        (IS("resume-read-error") && reads == 3) ||
        (IS("restore-read-error") && reads == 4)) {
        injected = true;
        return -ETIMEDOUT;
    }
    *value = level;
    return 0;
}

static int shiba_dsim_set_dbv(void *base, void *dphy, u16 target)
{
    assert(base && dphy && reads && shiba_dsim.lock.held);
    ++writes;
    assert(writes <= 2 && target == (writes == 1 ? 0 : original));
    if ((IS("blank-ignored") && !target) || (IS("restore-ignored") && target)) {
        injected = true;
        return 0;
    }
    /* A command can take effect even when completion times out. */
    level = target;
    if ((IS("blank-write-error") && !target) || (IS("restore-write-error") && target)) {
        injected = true;
        return -ETIMEDOUT;
    }
    return 0;
}
"""
source += irq['fn'](dsim, 'shiba_ram_display_blank')
source += irq['fn'](dsim, 'shiba_ram_display_restore')

checks = r"""
/* Run the timer control, then a separate Power attempt if the first passed. */
static void cycle(bool power)
{
    unsigned int before = wakes;
    reads = writes = 0;
    injected = false;
    bool invalid = IS("unregistered") || IS("below-minimum");
    if (invalid)
        shiba_dsim.inherited = IS("unregistered") ? 0 : 208;
    if (IS("changed"))
        level++;
    int ret = ram_begin();
    if (IS("read-error") || IS("blank-ignored") || IS("blank-read-error") ||
        IS("blank-write-error") || invalid || IS("changed")) {
        assert(ret < 0);
        /* suspend_devices_and_enter always reaches .end, even on failed .begin. */
        ram_end();
        assert(!armed && !owner && !wake_timer.expires);
        assert(wakes == before && !matched_irq && level == original + IS("changed"));
        assert(!shiba_dsim.lock.held && !shiba_dsim.restore_pending);
        if (invalid || IS("changed"))
            assert(!writes && reads == IS("changed"));
        else
            assert(injected && writes == (IS("read-error") ? 0 : 2));
        return;
    }
    assert(!ret && reads == 2 && writes == 1 && !level && !shiba_dsim.lock.held);
    assert(shiba_dsim.restore_pending && shiba_ram_display_blank() < 0);
    assert(!s3c2410wdt_zuma_sleep(&cl0, false));
    if (IS("device-error")) {
        ram_end();
        assert(!owner && !armed && !wake_timer.expires && !matched_irq);
        assert(level == original && wakes == before && writes == 2 && reads == 4);
        assert(!shiba_dsim.restore_pending && !shiba_dsim.lock.held);
        return;
    }
    if (power)
        assert(!zuma_ram_key_wake(&irq1, true));
    assert(!ram_key_prepare_late());
    ram_check();
    assert(wake_timer.expires == (power ? 22000 : 2000));
    assert(!level);
    s2idle_state = S2IDLE_STATE_ENTER;
    if (power && !IS("fallback")) {
        now += 5 * NSEC_PER_SEC;
        wakeline = irq1.irq;
        shiba_ram_key_edge(irq1.irq);
    } else {
        now += wake_timer.expires * NSEC_PER_MSEC;
        wake_timeout(&wake_timer);
    }
    s2idle_state = 0;
    if (power)
        assert(!zuma_ram_key_wake(&irq1, false));
    assert(!s3c2410wdt_zuma_sleep(&cl0, true));
    assert(!level && writes == 1);
    if (IS("lost-blank"))
        level = 55;
    ram_end();
    assert(!armed && !owner && !wake_timer.expires && !shiba_dsim.lock.held);
    assert(!shiba_dsim.restore_pending && shiba_ram_display_restore() < 0);
    assert(writes == 2 && level == (IS("restore-ignored") ? 0 : original));
    if (IS("restore-ignored") || IS("restore-read-error") ||
        IS("restore-write-error") || IS("resume-read-error")) {
        assert(injected && wakes == before && !matched_irq);
    } else if (IS("lost-blank") || (power && IS("fallback"))) {
        assert(wakes == before && !matched_irq);
    } else {
        assert(reads == 4 && wakes == before + 1 && matched_irq == (power ? irq1.irq : 0));
    }
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    now = NSEC_PER_SEC;
    scenario = argv[1];
    bool second = !strncmp(scenario, "power-", 6);
    original = level = IS("minimum") ? 209 : IS("maximum") ? 3514 : 1432;
    shiba_dsim.base = &level;
    shiba_dsim.dphy = &original;
    shiba_dsim.inherited = original;
    current = &other;
    assert(ram_begin() == -EBUSY);
    ram_end();
    assert(!reads && !writes && !wakes && level == original);
    current = &pid1;
    if (second)
        scenario = "ok";
    cycle(false);
    if (second) {
        assert(wakes == 1);
        scenario = argv[1] + 6;
        cycle(true);
    }
    return 0;
}
"""

cases = ['ok', 'device-error', 'unregistered', 'below-minimum', 'changed', 'lost-blank', 'read-error',
         'resume-read-error', 'blank-ignored', 'blank-read-error',
         'blank-write-error', 'restore-ignored', 'restore-read-error', 'restore-write-error']
cases += ['power-' + case for case in cases + ['fallback']]
cases += ['minimum', 'maximum']
irq['run'](source + checks, cases)
print('PASS', len(cases), 'display suspend and restore fixtures')
