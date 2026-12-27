#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run RAM PID 1 against a clock with the real 45 s wake-counter window."""

from pathlib import Path
import subprocess
import tempfile


src = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"
init = (src / "init.c").read_text()
run = init[init.index("static bool run(void)"):init.index("int main(void)")]
model = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#define SHIBA_WLAN_TEST 1
#define SHIBA_WLAN_RESTART 1
#define SHIBA_WLAN_REPEAT 1
#define SHIBA_CORE_WATCHDOG 1
#define WAKES "wakes"
#define WDT "wdt/"
#define TEST "test"
#define WLAN_CYCLES 8
#define mount(...) 0
#define sleep(ms) assert(0)
#define dprintf(...) ((void)0)
#define acquire_watchdog() 7

static long now, last;
static unsigned int sleeps, starts, feeds, fault_at;
static bool checked;
static enum { GOOD, FEED, LOW, RADIO, LOST_WAKE } fault;

static long now_ms(void) { return now; }

static bool read_attr(const char *name, const char *value)
{
    if (strcmp(name, WAKES))
        return true;
    if (now >= 45000 || (fault == LOST_WAKE && sleeps == 6))
        return false;
    checked = sleeps == 6;
    return value[0] == '0' + (int) (sleeps <= 3 ? 0 : sleeps - 3);
}

static bool write_attr(const char *name, const char *value)
{
    if (!strcmp(name, "/sys/power/state")) {
        assert(!strcmp(value, "freeze") && starts == 1 && feeds == sleeps + 1);
        now += ++sleeps <= 3 ? 5000 : 2000;
    }
    return true;
}

static int write(int fd, const char *data, int size)
{
    assert(fd == 7 && size == 1 && *data == '.');
    if (fault == FEED && sleeps == 6 && starts + 1 == fault_at)
        return -1;
    last = now;
    feeds++;
    return 1;
}

static int time_left(void)
{
    if (fault == LOW && sleeps == 6 && starts + 1 == fault_at && last == now)
        return 57;
    return 59 - (now - last) / 1000;
}

static bool check_wlan(unsigned int n)
{
    assert(++starts == n);
    if (n > 1)
        assert(checked && sleeps == 6 && feeds == n + 5 && last == now);
    now += 4000;
    return !(fault == RADIO && n == fault_at);
}
"""
cases = r"""
int main(void)
{
    for (fault = GOOD; fault <= LOST_WAKE; fault++) {
        for (fault_at = 2; fault_at <= 8; fault_at++) {
            now = last = 1000;
            sleeps = starts = feeds = 0;
            checked = false;
            assert(run() == (fault == GOOD));
            assert(sleeps == 6);
            if (fault == GOOD)
                assert(starts == 8 && now > 45000 && feeds == 13);
            else if (fault == LOST_WAKE)
                assert(starts == 1);
            else
                assert(starts == fault_at - (fault != RADIO));
        }
    }
}
"""
with tempfile.TemporaryDirectory() as temp:
    binary = Path(temp) / "watchdog"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-x", "c", "-", "-o", binary],
                   input=model + run + cases, text=True, check=True)
    subprocess.run([binary], check=True, timeout=5)
print("Eight cycles passed across the wake-counter deadline. Lost wake, watchdog and radio failures stopped.")
