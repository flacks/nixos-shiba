#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the PID 1 suspend, interleaved and task-only loops with a fake clock."""

from pathlib import Path
import subprocess
import tempfile


src = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"
init = (src / "init.c").read_text()
# Stop at the end of run(), before either profile-specific main signature.
end = init.rindex("\n}", 0, init.index("\nint main(")) + 2
run = init[init.index("#ifdef SHIBA_WLAN_COMPARE\n#define FREEZE_TIMEOUT"):end]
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
#define SHIBA_PINCTRL 1
#define SHIBA_UFS 1
#define SHIBA_WLAN_STATION 1
#define PIN_DRIVER "pins"
#ifdef SHIBA_WLAN_INTERLEAVE
static const unsigned int steps_before_radio[] = {0, 4, 5, 6, 6, 6, 6, 6};
#define FIRST_FEED 1
#define WAKE_LIMIT 70000
#else
static const unsigned int steps_before_radio[] = {0, 6, 6, 6, 6, 6, 6, 6};
#define FIRST_FEED 2
#define WAKE_LIMIT 45000
#endif
static long now, last;
static bool announced;
static unsigned int sleeps, starts, feeds, fault_at, pins, reads, checked, marker;
static enum { GOOD, FEED, LOW, HIGH, RADIO, LOST_WAKE, PINS, STORAGE, OFFLINE } fault;

static long now_ms(void) { return now; }

#undef dprintf
#define dprintf(fd, ...) check_marker(__VA_ARGS__, 0U)
static void check_marker(const char *fmt, unsigned int n, ...)
{
    if (!strcmp(fmt, "<5>shiba-ram-init: interleave\n")) {
        assert(!announced && !starts && reads == 1);
        announced = true;
    }
    if (!strcmp(fmt, "<5>shiba-ram-init: repeat cycle=%u\n"))
        assert(n == ++marker && n == starts + 1 && n > 1 && last == now);
}

static bool check_pins(const char *path, unsigned int n)
{
    assert(n == sleeps && pins++ == n && !strcmp(path, PIN_DRIVER));
    return !(fault == PINS && sleeps == fault_at);
}

static bool check_ufs(unsigned int n)
{
    assert(n == sleeps && reads++ == n && reads == pins);
    return !(fault == STORAGE && sleeps == fault_at);
}

static bool read_attr(const char *name, const char *value)
{
    if (!strcmp(name, "/sys/devices/system/cpu/online")) {
        assert(checked == sleeps);
        return !(fault == OFFLINE && sleeps == fault_at);
    }
    if (strcmp(name, WAKES))
        return true;
    if (now >= WAKE_LIMIT || (fault == LOST_WAKE && sleeps == fault_at))
        return false;
    if (sleeps)
        assert(reads == sleeps + 1);
    checked = sleeps;
    return value[0] == '0' + (int) (sleeps <= 3 ? 0 : sleeps - 3);
}

static bool write_attr(const char *name, const char *value)
{
    if (!strcmp(name, "/sys/power/state")) {
        assert(!strcmp(value, "freeze") && sleeps < 6);
        assert(starts < WLAN_CYCLES && sleeps < steps_before_radio[starts]);
        assert(last == now && feeds == sleeps + 1 + starts - (FIRST_FEED - 1));
        now += ++sleeps <= 3 ? 5000 : 2000;
    }
    return true;
}

static bool due(void)
{
    return starts + 1 == fault_at && sleeps == steps_before_radio[starts];
}

static int write(int fd, const char *data, int size)
{
    assert(fd == 7 && size == 1 && *data == '.');
    if (fault == FEED && due())
        return -1;
    last = now;
    feeds++;
    return 1;
}

static int time_left(void)
{
    if ((fault == LOW || fault == HIGH) && due() && last == now)
        return fault == LOW ? 57 : 61;
    return 59 - (now - last) / 1000;
}

static bool check_wlan(unsigned int n)
{
    assert(announced == (FIRST_FEED == 1));
    assert(n == ++starts && n <= WLAN_CYCLES && marker == n);
    assert(sleeps == steps_before_radio[n - 1] && checked == sleeps && reads == sleeps + 1);
    assert(feeds == sleeps + n - (FIRST_FEED - 1));
    if (n >= FIRST_FEED)
        assert(last == now);
    now += 8000;
    return !(fault == RADIO && n == fault_at);
}
"""
cases = r"""
int main(void)
{
    for (fault = GOOD; fault <= OFFLINE; fault++) {
        bool after_sleep = fault >= LOST_WAKE;
        for (fault_at = after_sleep ? 1 : FIRST_FEED;
             fault_at <= (after_sleep ? 6 : WLAN_CYCLES); fault_at++) {
            now = last = 1000;
            sleeps = starts = feeds = checked = reads = pins = 0;
            announced = false;
            marker = 1;
            assert(run() == (fault == GOOD));
            if (fault == GOOD) {
                assert(sleeps == 6 && starts == 8 && now > WAKE_LIMIT);
                assert(feeds == (FIRST_FEED == 1 ? 14 : 13));
            } else if (after_sleep) {
                assert(sleeps == fault_at && starts > 0 && starts < WLAN_CYCLES);
                assert(steps_before_radio[starts - 1] < sleeps && steps_before_radio[starts] >= sleeps);
            } else {
                assert(sleeps == steps_before_radio[fault_at - 1]);
                assert(starts == fault_at - (fault != RADIO));
            }
            assert(marker == (starts ? starts : 1));
        }
    }
}
"""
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
    for program in (model + run + cases, "#define SHIBA_WLAN_INTERLEAVE 1\n" + model + run + cases,
                    compare + run + comparison_cases):
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", "-x", "c", "-", "-o", binary],
                       input=common + program, text=True, check=True)
        subprocess.run([binary], check=True, timeout=5)
print("Eight cycles passed across the wake-counter deadline. Lost wake, watchdog and radio failures stopped.")
print("Interleaved radio starts followed steps 0, 4, 5 and 6. Failed storage or CPU checks blocked restart.")
print("Seven task freezes passed. Invalid holds, unexpected wakes and storage failures blocked restart.")
