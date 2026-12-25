// SPDX-License-Identifier: GPL-2.0-only
/* Isolate staging and the optional region 1 toggle from the PLL and pin
 * model. No address write is permitted while any viewport is enabled.
 */
#include <assert.h>
#include <errno.h>
#include <linux/pci_regs.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define __iomem
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define pr_err(...) (++errors)
typedef uint32_t u32;

struct shiba_phy_io {
    void *bridge, *outbound, *elbi, *clkreq, *cfg;
    u32 retained;
};

static u32 bridge[16], elbi[0x58/4], atu[0x41c/4], saved[ARRAY_SIZE(atu)];
static struct shiba_phy_io regs;
static unsigned int reads, writes, guards, sleeps, errors;
static unsigned int bad_read, drop, bad_guard, interference;
static unsigned int order[10];
static bool toggle, stuck;
static unsigned int delay, stale_zero, clears, enables, foreign;

static int shiba_pma_setting_check(struct shiba_phy_io *r, bool l2)
{
    assert(r == &regs && !l2);
    return ++guards == bad_guard ? -EIO : 0;
}

static void usleep_range(int low, int high)
{
    assert(low == 10 && high == 20);
    sleeps++;
}

static u32 readl(const void *addr)
{
    if (++reads == bad_read)
        return ~0U;
    if (addr == &atu[0x204/4] && atu[0x204/4] == BIT(31)) {
        if (!clears && delay) {
            delay--;
            return 0;
        }
        if (clears && stale_zero) {
            stale_zero--;
            return 0;
        }
    }
    return *(const u32 *)addr;
}

static void writel(u32 value, void *addr)
{
    u32 *p = addr;
    assert(!elbi[0x54/4] && bridge[1] == 0x00100000 && !bridge[6]);
    assert(!atu[1] && !atu[0x404/4]);
    assert(p == &atu[0x204/4] || p == &atu[0x208/4] ||
           p == &atu[0x210/4] || p == &atu[0x214/4]);
    assert(writes < ARRAY_SIZE(order));
    order[writes++] = (p - atu) * 4;
    if (p == &atu[0x204/4]) {
        assert(toggle && (*p == 0 || *p == BIT(31)));
        if (value) {
            assert(value == BIT(31) && !*p && writes == 4 && !enables && !clears);
            assert(!atu[0x200/4] && !atu[0x20c/4] && !atu[0x218/4]);
            assert(atu[0x208/4] == 0x60000000 && atu[0x210/4] == 0x605fffff);
            assert(atu[0x214/4] == 0x60000000);
            enables++;
        } else {
            assert(enables == 1 && clears < 2);
            clears++;
            if (stuck)
                return;
        }
        if (writes != drop)
            *p = value;
        if (value && foreign)
            atu[foreign/4] = 0x80000001;
        return;
    }
    assert(!atu[0x204/4] && (!enables || clears));
    u32 idle = saved[p - atu];
    u32 staged = p == &atu[0x210/4] ? 0x605fffff : 0x60000000;
    assert((*p == idle && value == staged) || (*p == staged && value == idle));
    if (writes != drop)
        *p = value;
    if (writes == 3 && interference)
        atu[interference/4] = 0x80000000;
}

#include "atu-stage.h"

static void reset(void)
{
    memset(atu, 0, sizeof(atu));
    for (unsigned int i = 0; i < 3; i++)
        atu[(0x200*i + 0x10)/4] = 0xfff;
    memcpy(saved, atu, sizeof(saved));
    bridge[1] = 0x00100000;
    bridge[3] = 0x00010000;
    bridge[9] = 0x00010001;
    bridge[15] = 0x1ff;
    regs = (struct shiba_phy_io){ .bridge = bridge, .outbound = atu, .elbi = elbi };
    reads = writes = guards = sleeps = errors = bad_read = drop = bad_guard = interference = 0;
    delay = stale_zero = clears = enables = foreign = 0;
    stuck = false;
}

static void fault(void)
{
    assert(shiba_atu_stage(&regs, toggle) < 0);
    assert(!memcmp(atu, saved, sizeof(atu)));
}

static void exercise(bool active)
{
    const unsigned int offsets[] = { 0x208, 0x210, 0x214, 0x214, 0x210, 0x208 };
    const unsigned int cycle[] = { 0x208, 0x210, 0x214, 0x204, 0x204, 0x214, 0x210, 0x208 };
    toggle = active;
    reset();
    assert(!shiba_atu_stage(&regs, toggle));
    assert(!memcmp(atu, saved, sizeof(atu)) && !errors);
    if (toggle) {
        assert(writes == ARRAY_SIZE(cycle) && !memcmp(order, cycle, sizeof(cycle)));
        assert(sleeps == 5 && guards == 28 && reads == 525 && enables == 1 && clears == 1);
    } else {
        assert(writes == ARRAY_SIZE(offsets) && !memcmp(order, offsets, sizeof(offsets)));
        assert(sleeps == 3 && guards == 19 && reads == 358);
    }
    unsigned int nr = reads, ng = guards, nw = writes;
    for (unsigned int i = 1; i <= nr; i++) {
        reset();
        bad_read = i;
        fault();
        if (i <= 82)
            assert(!writes);
    }
    for (unsigned int i = 1; i <= ng; i++) {
        reset();
        bad_guard = i;
        fault();
    }
    for (unsigned int i = 1; i <= nw; i++) {
        reset();
        drop = i;
        fault();
        if (toggle && i == 4)
            assert(writes == 8 && clears == 1 && sleeps == 9);
        else if (i > 3)
            assert(writes == nw + 1 && !errors);
    }
    reset();
    regs.clkreq = &regs;
    fault();
    regs.clkreq = NULL;
    regs.cfg = &regs;
    fault();
    regs.cfg = NULL;
    regs.retained = 0x400;
    fault();
    assert(!reads && !writes);
    for (unsigned int i = 0; i < 3; i++) {
        reset();
        atu[(i*0x200 + 4)/4] = 0x80000000;
        assert(shiba_atu_stage(&regs, toggle) < 0 && !writes);
    }
    /* Never undo into an enabled viewport or overwrite a foreign value. */
    const unsigned int unsafe[] = { 0x204, 0x214 };
    for (unsigned int i = 0; i < ARRAY_SIZE(unsafe); i++) {
        reset();
        interference = unsafe[i];
        assert(shiba_atu_stage(&regs, toggle) < 0 && writes == 3 && errors == 1);
        assert(atu[interference/4] == 0x80000000);
    }
    printf("ATU %s passed %u read faults, %u guard faults and %u dropped writes.\n",
           toggle ? "toggle" : "staging", nr, ng, nw);
}

int main(void)
{
    exercise(false);
    exercise(true);
    for (unsigned int i = 1; i <= 5; i++) {
        reset();
        delay = i;
        assert(shiba_atu_stage(&regs, true) == (i == 5 ? -ETIMEDOUT : 0));
        assert(!delay && enables == 1 && clears == 1 && !errors);
        assert(!memcmp(atu, saved, sizeof(atu)));
    }
    for (unsigned int i = 0; i <= 3; i++) {
        reset();
        stuck = true;
        stale_zero = i;
        assert(shiba_atu_stage(&regs, true) < 0 && errors == 1);
        assert(enables == 1 && clears == 2 && writes == 6 && atu[0x204/4] == BIT(31));
        assert(atu[0x208/4] == 0x60000000 && atu[0x210/4] == 0x605fffff);
        assert(atu[0x214/4] == 0x60000000 && !stale_zero);
    }
    /* Preserve an unknown control word. If the address changed underneath
     * the driver, stop translation and leave the foreign word untouched.
     */
    for (unsigned int i = 0; i < 2; i++) {
        reset();
        foreign = i ? 0x214 : 0x204;
        assert(shiba_atu_stage(&regs, true) < 0 && errors == 1);
        assert(atu[foreign/4] == 0x80000001 && writes == (i ? 6 : 4));
        assert(i ? !atu[0x204/4] : !clears);
    }
    puts("ATU timeout, stuck enable, stale reads and foreign words passed.");
}
