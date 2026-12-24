// SPDX-License-Identifier: GPL-2.0-only
/* Workstation only. No device access or kernel write permissions. */
#include <stdbool.h>
#include <stdatomic.h>
#include <sys/wait.h>
#include <unistd.h>

#define HOST_BIT10
#define CONFIG_SHIBA_WLAN_RETAIN_TEST 1
static bool bit10_blocked;
static int bit10_result;
#include "fixture.h"

enum scenario {
    CLEAN_SET, WRITE_REJECTED, WRITE_DROPPED, WRITE_LATE_ERROR,
    PRE_READ_ERROR, PRE_UNEXPECTED, PRE_PIN,
    REPLY_IO, REPLY_BIT_LOST, REPLY_FOREIGN, REPLY_INVALID,
    REPEATED_IO, REPEATED_MISMATCH, STABLE_INVALID,
    DOWN_BIT_LOST, DOWN_FOREIGN, DOWN_ACTIVE, CLOCK_CHANGE, CLOCK_IO,
    ISOLATE_BIT_LOST, ISOLATE_FOREIGN,
    ISOLATE_ERROR, ISOLATE_RETRY, ISOLATE_STUCK,
    RESTART_ISOLATED, RESTART_ACTIVE,
};
static const u32 unqualified[] = {0, 0xc1, 0x400, 0x4c1, 0x601, 0x6c1, ~0U};
static enum scenario scenario;
static unsigned position, requests, samples_taken, calls, successes;
/* The simulated hardware latch is independent of the software expectation. */
static u32 latch;
static bool measuring;

static int observe(struct regmap *map, unsigned reg, unsigned *word)
{
    int ret = regmap_read(map, reg, word);

    if (ret)
        return ret;
    *word |= latch;
    if (scenario == RESTART_ACTIVE)
        *word |= 1;
    if (measuring) {
        unsigned n = samples_taken++;

        if (!n && scenario == PRE_READ_ERROR)
            return -EIO;
        if (!n && scenario == PRE_UNEXPECTED)
            *word |= 0x400;
        if (n && scenario == STABLE_INVALID)
            *word = unqualified[position - 1];
        if (n == position || n == position + 2) {
            if (scenario == REPEATED_IO)
                return -EIO;
            if (scenario == REPEATED_MISMATCH)
                *word |= 0x200;
        }
        if (n && n == position) {
            if (scenario == REPLY_IO)
                return -EIO;
            if (scenario == REPLY_BIT_LOST)
                *word &= ~0x400U;
            if (scenario == REPLY_FOREIGN)
                *word |= 0x200;
            if (scenario == REPLY_INVALID)
                *word = ~0U;
        }
    }
    if (settle && !clears && down_samples == position) {
        if (scenario == DOWN_ACTIVE)
            *word = 0x401;
        if (scenario == DOWN_BIT_LOST)
            *word &= ~0x400U;
        if (scenario == DOWN_FOREIGN)
            *word |= 0x200;
    }
    if (clears && scenario == ISOLATE_BIT_LOST)
        *word &= ~0x400U;
    if (clears && scenario == ISOLATE_FOREIGN)
        *word |= 0x200;
    return 0;
}

/* Delegate isolation to the existing mock and model bit 10 separately. */
static int request(struct regmap *map, unsigned reg, u32 mask, u32 value)
{
    if (mask == 1)
        return regmap_update_bits(map, reg, mask, value);
    assert(map == &pmu && reg == 0x3ec8 && mask == 0x400 && value == mask);
    assert(!requests && !latch && samples_taken == 1);
    assert(powered && low && rst.taken && en.taken && clkreq.taken);
    assert(seq_trial && programmed == 83 && nak && hold_l2 == 0xf00);
    assert(hold_exit == 1 && gen3_live == 0x2001 && !strcmp(hold_order, "LX"));
    assert(input == 4 && source == 7 && level == 0x15 && gate == 0x10141);
    requests++;
    if (scenario == WRITE_REJECTED)
        return -EIO;
    if (scenario != WRITE_DROPPED)
        latch = value;
    return scenario == WRITE_LATE_ERROR ? -EIO : 0;
}

struct shiba_phy_io;
static int measure_retain(struct shiba_phy_io *regs);
#define regmap_update_bits request
#define regmap_read observe
#define readl(p) (assert(!bit10_blocked), readl(p))
#define writel(v, p) do { assert(!bit10_blocked); writel(v, p); } while (0)
#include "driver.h"

static int measure_retain(struct shiba_phy_io *regs)
{
    assert(regs->retain_test && !regs->retained && !regs->uncertain);
    measuring = true;
    if (scenario == PRE_PIN)
        pin_fail = pin_step + position;
    int ret = shiba_phy_retain(regs);
    measuring = false;
    bit10_blocked = regs->uncertain;
    return ret;
}

#define main control_main
#include "cases.h"
#undef main

static int shiba_wlan_sample(struct shiba_wlan_clocks *c, struct shiba_wlan_elbi *e,
                             enum shiba_wlan_action action)
{
    assert(c && e && action == SHIBA_WLAN_RETAIN && !calls);
    calls++;
    powered = true;
    bool bad_down = scenario >= DOWN_BIT_LOST && scenario <= DOWN_ACTIVE;
    input_test(SHIBA_WLAN_SEQUENCE, bad_down ? DOWN_OTHER : DOWN_PMU, NULL);
    return bit10_result;
}

/* Use the actual one-shot guard. A new process models new kernel state. */
#undef pr_info
#undef pr_err
#define pr_info(...) successes++
#define pr_err(...) do {} while (0)
typedef uint64_t u64;
typedef atomic_int atomic_t;
#define ATOMIC_INIT(value) (value)
#define atomic_xchg atomic_exchange
#include "trigger.h"

static bool logged(const char *text)
{
    for (unsigned i = 0; i < errors; i++)
        if (strstr(messages[i], text))
            return true;
    return false;
}

static void run(void)
{
    bool stale = scenario == RESTART_ISOLATED || scenario == RESTART_ACTIVE;
    bool pre = scenario >= PRE_READ_ERROR && scenario <= PRE_PIN;
    bool recheck = scenario >= REPLY_IO && scenario <= STABLE_INVALID;
    bool blocked = scenario >= REPEATED_IO && scenario <= STABLE_INVALID;
    bool bad_down = scenario >= DOWN_BIT_LOST && scenario <= DOWN_ACTIVE;
    bool changed = !pre && scenario != WRITE_REJECTED && scenario != WRITE_DROPPED;

    assert(shiba_wlan_phy_trial(&port, &rst, &en, NULL, SHIBA_WLAN_RETAIN) == -EINVAL);
    latch = stale ? BIT(10) : 0;
    if (scenario == CLOCK_CHANGE || scenario == CLOCK_IO) {
        post_fail = position;
        post_invalid = scenario == CLOCK_IO;
    }
    if (scenario == ISOLATE_ERROR) cleanup = ISOLATION_WRITE;
    if (scenario == ISOLATE_RETRY) cleanup = ISOLATION_RETRY;
    if (scenario == ISOLATE_STUCK) cleanup = ISOLATION_STUCK;
    assert(shiba_wlan_trigger(SHIBA_WLAN_RETAIN, 0) == -EINVAL && !calls);
    int ret = shiba_wlan_trigger(SHIBA_WLAN_RETAIN, 1);
    assert(shiba_wlan_trigger(SHIBA_WLAN_RETAIN, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_PERST, 1) == -EALREADY);
    assert(shiba_wlan_trigger(SHIBA_WLAN_POWERED_SEQUENCE, 1) == -EALREADY);
    assert(calls == 1 && !mapped && !claims && !low && !en.taken && !rst.taken && !clkreq.taken);
    assert(successes == (scenario == CLEAN_SET));
    assert(latch == (changed ? 0x400U : 0U));
    if (stale) {
        assert(ret == -EBUSY && !requests && !sets && !clears && !steps && !reports);
        return;
    }
    assert(requests == !pre && sets == 1);
    assert(clears == (scenario == ISOLATE_RETRY || scenario == ISOLATE_STUCK ? 2U : 1U));
    assert(pmu.value == (scenario == ISOLATE_STUCK ? 1 : 0xc0));
    if (scenario == ISOLATE_RETRY) assert(ret == -EAGAIN);
    if (scenario == ISOLATE_STUCK || scenario == ISOLATE_ERROR) assert(ret == -EIO);
    if (pre)
        assert(samples_taken == (scenario != PRE_PIN));
    else
        assert(samples_taken == (recheck ? 5U : 3U));
    assert(bit10_blocked == blocked);
    if (scenario == CLEAN_SET) {
        assert(!ret && !errors && reports == 6);
        assert(!strcmp(info[0], "PMU bit 10 active=00000401 samples=2 restart required\n"));
        assert(strstr(info[2], "checks=24\n"));
        assert(strstr(info[4], "pmu=000004c1"));
        assert(!strcmp(info[5], "PMA cal isolation=000004c0 analog=skipped\n"));
    } else {
        assert(ret < 0 && errors && !reports);
        assert(logged("restart required"));
        assert(logged("uncertain=1") == blocked);
        assert(logged("clocks_restored=0") == (blocked || bad_down || post_fail));
        assert(logged("isolation=0 ") == (!blocked && scenario < ISOLATE_BIT_LOST));
    }
    if (blocked) {
        assert(!strcmp(hold_order, "LX") && !down_writes && !restore_writes);
        return;
    }
    bool unwind = scenario >= WRITE_REJECTED && scenario <= REPLY_INVALID;
    assert(!strcmp(hold_order, unwind ? "LXxl" : "LXGgxl"));
    assert(hold_l2 == 0xc00 && !hold_exit && gen3_live == 0x2001 && !nak);
    assert(input == 4 && source == 7 && settle == 1 && down_writes == 10 && access_lost);
    if (bad_down) {
        assert(!post_down_reads && !restore_writes && gate == 0x10141 && level == 0x14);
    } else if (post_fail) {
        assert(post_step == post_fail && gate == 0x10140);
        assert(restore_writes == (post_fail > 2 * POST_COUNT));
        assert(level == (restore_writes ? 0U : 0x14U));
    } else {
        assert(post_step == 4 * POST_COUNT && restore_writes == 1 && down_samples == 7);
        assert(!level && gate == 0x10140);
    }
}

int main(void)
{
    unsigned count = 0;
    for (scenario = CLEAN_SET; scenario <= RESTART_ACTIVE; scenario++) {
        unsigned limit = 1;
        if (scenario == PRE_PIN)
            limit = 4;
        else if (scenario == STABLE_INVALID)
            limit = ARRAY_SIZE(unqualified);
        else if (scenario >= REPLY_IO && scenario <= DOWN_ACTIVE)
            limit = 2;
        else if (scenario == CLOCK_CHANGE || scenario == CLOCK_IO)
            limit = 4 * POST_COUNT;
        for (position = 1; position <= limit; position++) {
            pid_t child = fork();
            assert(child >= 0);
            if (!child) {
                run();
                _exit(0);
            }
            int status;
            assert(waitpid(child, &status, 0) == child);
            if (!WIFEXITED(status) || WEXITSTATUS(status)) {
                fprintf(stderr, "Bit 10 scenario %d position %u failed\n", scenario, position);
                return 1;
            }
            count++;
        }
    }
    printf("WLAN bit 10 driver passed %u simulated boots with one-shot and retained-bit checks.\n", count);
    return 0;
}
