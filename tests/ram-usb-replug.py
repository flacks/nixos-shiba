#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise both cable waits without a USB device or real clock."""
from pathlib import Path
import subprocess
import tempfile


source = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"
model = r"""
#include <assert.h>
#include <limits.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SHIBA_RAM_USB_TCPM 1
#define TCPM "/sys/bus/i2c/devices/20-0025"
#define TCPM_CC1 "cc=0x13 power=0x0d detect=1 present=1\n"
#define TCPM_CC2 "cc=0x1c power=0x0d detect=1 present=1\n"
static int logfd = STDOUT_FILENO;
static long ms, removed, duration;
static unsigned int cc, feeds, echoes;
static const char *fault;
#define fail(s) (!strcmp(fault, s))

static long now_ms(void) { return ms; }
static int advance(long delta) { ms += delta; assert(ms < 210000); return 0; }
static int ping(int fd, const char *buf, size_t n)
{
    assert(fd == 41 && n == 1 && buf[0] == '.' && !echoes);
    assert(feeds <= 8 && ms == feeds * 20000);
    ++feeds;
    return fail("watchdog") ? -1 : 1;
}

static bool tcpm_line(const char *path, char *buf, size_t size)
{
    bool off = ms >= removed && ms < removed + duration;
    const char *value;
    if (!strcmp(path, TCPM "/link")) {
        if (fail("read")) return false;
        if (ms < removed || fail("no handoff"))
            value = "armed irq=18 enabled=1 threads=0 cc=0 power=0 errors=0 faulted=0\n";
        else if (fail("io"))
            value = "managing irq=18 enabled=1 threads=1 cc=1 power=1 errors=1 faulted=0\n";
        else if (off || fail("stale") || (echoes && fail("after")))
            value = "managing irq=18 enabled=1 threads=1 cc=1 power=1 errors=0 faulted=0\n";
        else if (echoes && fail("changed"))
            value = "managing irq=18 enabled=1 threads=5 cc=3 power=2 errors=0 faulted=0\n";
        else
            value = "managing irq=18 enabled=1 threads=4 cc=3 power=2 errors=0 faulted=0\n";
    } else {
        assert(!strcmp(path, "/sys/class/net/usb0/carrier"));
        value = fail("carrier") ? "?\n" : off && !fail("stuck") ? "0\n" : "1\n";
    }
    assert(strlen(value) < size);
    strcpy(buf, value);
    return true;
}
static bool tcpm_irq_owner(unsigned int irq) { return irq == 18 && !fail("irq"); }
static int partner(const char *path, int mode)
{
    assert(!strcmp(path, "/sys/class/typec/port0-partner") && mode == F_OK);
    return fail("partner");
}
static bool read_attr(const char *path, const char *expected)
{
    if (fail(path)) return false;
    if (!strcmp(path, TCPM "/status"))
        return !strcmp(expected, cc == 0x13 ? TCPM_CC1 : TCPM_CC2);
    if (!strcmp(path, TCPM "/data_path"))
        return !strcmp(expected, cc == 0x13 ?
            "switch=0x09 role=0x0e bc_ctrl=0x81 bc_status=0x01\n" :
            "switch=0x09 role=0x0b bc_ctrl=0x81 bc_status=0x01\n");
    if (!strcmp(path, "/sys/class/typec/port0/data_role")) return !strcmp(expected, "[device]\n");
    if (!strcmp(path, "/sys/class/typec/port0/power_role")) return !strcmp(expected, "[sink]\n");
    assert(!strcmp(path, "/sys/class/net/usb0/carrier"));
    return !strcmp(expected, "1\n");
}
static bool check_udc(unsigned int step)
{
#ifdef SHIBA_RAM_USB_MANAGED
    assert(step == 2);
#else
    assert(step == 7);
#endif
    assert(!echoes && ms == removed + duration + 2000);
    echoes++;
    return !fail("echo");
}
#define write ping
#define usleep(x) advance((x) / 1000)
#define sleep(x) advance((x) * 1000)
#define access partner
#include "usb-replug.h"

static bool run(long start, long interval, unsigned int pin, const char *problem)
{
#ifdef SHIBA_RAM_USB_MANAGED
    replug_baseline = (struct replug_counts){};
#endif
    ms = feeds = echoes = 0;
    removed = start;
    duration = interval;
    cc = pin;
    fault = problem;
    return check_replug(41, 18, cc);
}
int main(void)
{
    assert(run(2000, 8000, 0x13, "") && feeds == 1 && echoes == 1);
#ifdef SHIBA_RAM_USB_MANAGED
    for (int i = 0; i < 5; i++)
        assert(replug_connected(18, 0x13, NULL));
    fault = "changed";
    assert(!replug_connected(18, 0x13, NULL));
    assert(!run(2000, 8000, 0x13, "changed") && echoes == 1);
#endif
    assert(run(179900, 24900, 0x1c, "") && feeds == 9 && echoes == 1);
    assert(run(20000, 1000, 0x13, "") && feeds == 1 && echoes == 1);
    assert(!run(180000, 1000, 0x13, "") && feeds == 9 && !echoes);
    assert(!run(15000, 900, 0x13, "") && !echoes);
    assert(!run(4000, 25000, 0x13, "") && !echoes);
    assert(!run(4000, 5000, 0x10, "") && !feeds);
    const char *problems[] = {
        "watchdog", "io", "read", "carrier", "no handoff", "stale", "stuck", "irq", "partner",
        TCPM "/status", TCPM "/data_path", REPLUG_PORT "/data_role",
        REPLUG_PORT "/power_role", REPLUG_CARRIER,
    };
    for (unsigned int i = 0; i < sizeof(problems) / sizeof(problems[0]); i++)
        assert(!run(8000, 5000, 0x13, problems[i]) && !echoes);
    assert(!run(8000, 5000, 0x13, "echo") && echoes == 1);
    assert(!run(8000, 5000, 0x13, "after") && echoes == 1);
    struct replug_counts counts;
    const char *invalid[] = {"-1", "01", "0", "4294967296", "10000000000", "1a", "", "+1"};
    for (unsigned int i = 0; i < sizeof(invalid) / sizeof(invalid[0]); i++) {
        char buf[128];
        snprintf(buf, sizeof(buf), "managing irq=18 enabled=1 threads=%s cc=1 power=1 errors=0 faulted=0\n",
                 invalid[i]);
        assert(!replug_link(buf, 18, &counts));
    }
    assert(!replug_link("managing irq=18 enabled=1 threads=1 cc=2 power=1 errors=0 faulted=0\n", 18, &counts));
    assert(!replug_link("managing irq=19 enabled=1 threads=1 cc=1 power=1 errors=0 faulted=0\n", 18, &counts));
    return 0;
}
"""

with tempfile.TemporaryDirectory() as d:
    exe = Path(d) / "wait"
    for flags in ([], ["-DSHIBA_RAM_USB_MANAGED=1"]):
        subprocess.run(["cc", *flags, "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", "-I", source, "-x", "c", "-", "-o", exe],
                       input=model, text=True, check=True)
        subprocess.run([exe], stdout=subprocess.DEVNULL, timeout=3, check=True)
print("Both detach windows, stable managed IRQ counts, USB roles, echo and bounded watchdog waits passed.")
