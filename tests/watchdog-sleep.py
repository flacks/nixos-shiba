#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise both real Samsung PM callbacks with a live Zuma watchdog."""
from pathlib import Path
import subprocess
import sys
import tempfile


driver = (Path(sys.argv[1]) / "drivers/watchdog/s3c2410_wdt.c").read_text()
start = driver.index("static int s3c2410wdt_zuma_sleep(")
end = driver.index("static DEFINE_SIMPLE_DEV_PM_OPS(", start)
prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>

struct watchdog_device { unsigned int timeout; };
struct variant { unsigned int quirks; };
struct s3c2410_wdt {
    struct watchdog_device wdt_device;
    struct variant *drv_data;
    unsigned int wtcon_save, wtdat_save;
};
struct device { struct s3c2410_wdt *wdt; };

#define QUIRK_ZUMA_BOOT_HANDOFF 1
#define S3C2410_WTCON_ENABLE (1U << 5)
#define dev_get_drvdata(dev) ((dev)->wdt)
#define dev_info(dev, ...) ((void)sizeof(printf(__VA_ARGS__)))
#define readl(addr) (assert(false), 0)
#define writel(value, addr) assert(false)
#define s3c2410wdt_enable(wdt, state) (assert(false), 0)
#define s3c2410wdt_stop(wdd) assert(false)

static bool owner, active, running;
static unsigned int seconds_left, reads;
#define shiba_ram_s2idle_active() owner
#define watchdog_active(wdd) active
#define watchdog_hw_running(wdd) running
#define s3c2410wdt_zuma_timeleft(wdd) (reads++, seconds_left)
"""
cases = r"""
int main(void)
{
    struct variant v = {QUIRK_ZUMA_BOOT_HANDOFF};
    struct s3c2410_wdt wdt = {.drv_data = &v};
    struct device dev = {&wdt};

    for (unsigned int flags = 0; flags < 16; flags++) {
        owner = flags & 1;
        active = flags & 2;
        running = flags & 4;
        wdt.wdt_device.timeout = flags & 8 ? 60 : 30;
        for (seconds_left = 0; seconds_left <= 61; seconds_left++) {
            int expected = flags != 15 ? -EBUSY :
                (seconds_left >= 45 && seconds_left <= 60 ? 0 : -ETIME);

            reads = 0;
            assert(s3c2410wdt_suspend(&dev) == expected);
            assert(s3c2410wdt_resume(&dev) == expected);
            assert(reads == (flags == 15 ? 2 : 0));
        }
    }
}
"""
with tempfile.TemporaryDirectory() as directory:
    exe = Path(directory) / "callbacks"
    subprocess.run(["cc", "-x", "c", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-", "-o", exe],
                   input=prefix + driver[start:end] + cases, text=True, check=True)
    subprocess.run([exe], check=True)
