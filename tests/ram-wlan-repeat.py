#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the PID 1 suspend and task-only restart loops with a fake clock."""

from pathlib import Path
import subprocess
import tempfile


src = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"
init = (src / "init.c").read_text()
run = init[init.index("static bool run(void)"):init.index("int main(void)")]
common = r"""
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
"""

model = r"""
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
thaw = init[init.index("#ifdef SHIBA_WLAN_COMPARE\n#define FREEZE_TIMEOUT"):init.index("static bool run(void)")]
compare = r"""
#define SHIBA_WLAN_COMPARE 1
#define SHIBA_PINCTRL 1
#define SHIBA_UFS 1
#define PIN_DRIVER "pins"
#define WLAN_PORT "host"
static unsigned int starts, feeds, holds, reads, fault_at;
static long now;
static bool short_timeout;
static enum { GOOD, EARLY, LATE, REFUSED, WAKE, STORAGE } fault;
static long now_ms(void) { return now; }
static int time_left(void) { return 59; }

static bool read_attr(const char *name, const char *value)
{
    assert(strcmp(name, TEST) && strcmp(name, "/sys/power/state"));
    if (!strcmp(name, WAKES)) {
        assert(!strcmp(value, "0\n"));
        return !(fault == WAKE && holds == fault_at);
    }
    if (!strcmp(name, "/sys/power/pm_freeze_timeout"))
        return !short_timeout && !strcmp(value, "20000\n");
    return true;
}

static bool write_attr(const char *name, const char *value)
{
    if (!strcmp(name, "/sys/power/pm_async"))
        return !strcmp(value, "0");
    if (!strcmp(name, "/sys/power/pm_freeze_timeout")) {
        assert(!strcmp(value, short_timeout ? "20000\n" : "2000\n"));
        short_timeout = !short_timeout;
        return true;
    }
    assert(!strcmp(name, "host/freezer_test") && !strcmp(value, "freeze\n"));
    assert(short_timeout && starts == feeds && starts == holds + 1);
    ++holds;
    now += holds != fault_at ? 6000 : fault == EARLY ? 5699 : fault == LATE ? 8501 : 6000;
    return !(fault == REFUSED && holds == fault_at);
}

static int write(int fd, const char *data, int size)
{
    assert(fd == 7 && size == 1 && *data == '.' && ++feeds == starts);
    return 1;
}

static bool check_pins(const char *path, unsigned int n)
{
    return !strcmp(path, PIN_DRIVER) && n == holds && !short_timeout;
}

static bool check_ufs(unsigned int n)
{
    assert(n == holds && reads++ == n && !short_timeout);
    return !(fault == STORAGE && holds == fault_at);
}

static bool compare_sockets(unsigned int n)
{
    assert((!n && !starts && reads == 1) || (n == 9 && starts == 8 && reads == 8));
    return true;
}

static bool check_wlan(unsigned int n)
{
    assert(++starts == n && starts == reads && n == holds + 1 && !short_timeout);
    now += 10000;
    return true;
}
"""
comparison_cases = r"""
int main(void)
{
    for (fault = GOOD; fault <= STORAGE; fault++) {
        for (fault_at = 1; fault_at <= 7; fault_at++) {
            now = starts = feeds = holds = reads = 0;
            assert(run() == (fault == GOOD));
            assert(!short_timeout && feeds == holds);
            assert(holds == (fault == GOOD ? 7 : fault_at));
            assert(starts == (fault == GOOD ? 8 : fault_at));
        }
    }
}
"""

with tempfile.TemporaryDirectory() as temp:
    binary = Path(temp) / "watchdog"
    for program in (model + run + cases, compare + thaw + run + comparison_cases):
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", "-x", "c", "-", "-o", binary],
                       input=common + program, text=True, check=True)
        subprocess.run([binary], check=True, timeout=5)
print("Eight cycles passed across the wake-counter deadline. Lost wake, watchdog and radio failures stopped.")
print("Seven task freezes passed. Invalid holds, unexpected wakes and storage failures blocked restart.")
