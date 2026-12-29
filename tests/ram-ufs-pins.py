#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the RAM storage GPIO policy with and without the touch consumer."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile


source = Path(sys.argv[1]) / "drivers/pinctrl/samsung"
types = re.search(r"enum pincfg_type \{.*?\n\};", (source / "pinctrl-samsung.h").read_text(), re.S)
guard = re.search(r"static bool shiba_ram_ufs_pin\(.*?\n\}",
                  (source / "pinctrl-samsung.c").read_text(), re.S)
gpio = re.search(r"static bool shiba_ram_vcc\(.*?static int samsung_gpio_ram_high\(.*?\n\}",
                 (source / "pinctrl-samsung.c").read_text(), re.S)
assert types and guard and gpio
has_keys = "samsung_gpio_ram_key_input" in gpio[0]
has_consumer = "CONFIG_SHIBA_RAM_TOUCH_CONSUMER" in gpio[0]
if "--require-consumer" in sys.argv[2:] and not has_consumer:
    raise SystemExit("Missing RAM touch consumer GPIO policy")

model = r"""
#include <assert.h>
#include <stdbool.h>
#include <string.h>
typedef unsigned int u32;
#define IS_ENABLED(x) (x)
#define dev_name(device) ((device)->name)
/* This fixture isolates the storage profile. ram-side-key-pins.py also
 * compiles the real ALIVE mask with the UFS callbacks enabled together.
 */
#define CONFIG_SHIBA_RAM_SIDE_KEYS 0
#define BIT(n) (1U << (n))
#define shiba_ram_key_mask(bank) 0U
#define samsung_gpio_direction_input(gc, offset) (assert(false), 0)
static bool CONFIG_SHIBA_RAM_UFS_TEST;
struct device { const char *name; };
#include <errno.h>
struct gpio_chip { struct device *parent; const char *label; u32 ngpio; };
static int level, writes, requests, request_result;
static int gpiochip_generic_request(struct gpio_chip *gc, unsigned offset)
{
    ++requests;
#ifdef CONFIG_SHIBA_RAM_TOUCH_CONSUMER
    if (!strcmp(gc->label, "gpp21")) {
        assert(!strcmp(dev_name(gc->parent), "10c40000.pinctrl"));
        assert(gc->ngpio == 8 && offset == 2);
        return request_result;
    }
#endif
    assert(!strcmp(gc->label, "gpp0") && offset == 1);
    return request_result;
}
static int samsung_gpio_get(struct gpio_chip *gc, unsigned offset)
{
    assert(!strcmp(gc->label, "gpp0") && offset == 1);
    return level;
}
static int samsung_gpio_direction_output(struct gpio_chip *gc, unsigned offset, int value)
{
    assert(!strcmp(gc->label, "gpp0") && offset == 1 && value == 1);
    ++writes;
    return 0;
}
#define pr_info(...) ((void)0)
struct driver { struct device *dev; };
struct samsung_pin_bank { struct driver *drvdata; const char *name; u32 nr_pins; };
"""

test = r"""
static void check_touch_request(void)
{
    CONFIG_SHIBA_RAM_UFS_TEST = true;
    const u32 widths[] = { 8, 7, 9 };
    for (unsigned int variant = 0; variant < 12; variant++) {
        struct device dev = { variant & 1 ? "10c50000.pinctrl" : "10c40000.pinctrl" };
        struct gpio_chip gc = { &dev, variant & 2 ? "gpp20" : "gpp21", widths[variant >> 2] };
        for (u32 pin = 0; pin < 9; pin++) {
            bool allowed = false;
#ifdef CONFIG_SHIBA_RAM_TOUCH_CONSUMER
            allowed = !variant && pin == 2;
#endif
            requests = writes = 0;
            request_result = 0;
            assert(samsung_gpio_ram_request(&gc, pin) == (allowed ? 0 : -EPERM));
            assert(requests == (allowed ? 1 : 0));
            request_result = -EBUSY;
            assert(samsung_gpio_ram_request(&gc, pin) == (allowed ? -EBUSY : -EPERM));
            assert(requests == (allowed ? 2 : 0));
#if HAS_KEY_INPUT
            assert(samsung_gpio_ram_key_input(&gc, pin) == -EPERM);
#endif
            for (int value = 0; value <= 2; value++)
                assert(samsung_gpio_ram_high(&gc, pin, value) == -EPERM);
            assert(!writes);
        }
    }
}

int main(void)
{
    struct device dev;
    struct driver driver = { &dev };
    struct samsung_pin_bank bank = { .drvdata = &driver };

    for (unsigned int variant = 0; variant < 16; variant++) {
        CONFIG_SHIBA_RAM_UFS_TEST = !(variant & 1);
        dev.name = variant & 2 ? "10840000.pinctrl" : "13060000.pinctrl";
        bank.name = variant & 4 ? "gpp0" : "gph5";
        bank.nr_pins = variant & 8 ? 5 : 2;
        unsigned int allowed = 0;
        for (u32 pin = 0; pin < 4; pin++)
            for (u32 type = 0; type <= PINCFG_TYPE_NUM; type++)
                for (u32 val = 0; val < 16; val++) {
                    bool match = shiba_ram_ufs_pin(&bank, pin, type, val);
                    if (!match)
                        continue;
                    assert(!variant && pin < 2);
                    assert((type == PINCFG_TYPE_FUNC && val == 2) ||
                           (type == PINCFG_TYPE_DRV && !pin && val == 2) ||
                           (type == PINCFG_TYPE_CON_PDN && val == 3) ||
                           ((type == PINCFG_TYPE_PUD || type == PINCFG_TYPE_PUD_PDN) && !val));
                    allowed++;
                }
        assert(allowed == (variant ? 0 : 9));
        struct gpio_chip gc = { &dev, variant & 4 ? "gph5" : "gpp0", variant & 8 ? 2 : 5 };
        for (u32 pin = 0; pin < 5; pin++) {
            bool vcc = variant == 2 && pin == 1;
            requests = 0;
            assert(samsung_gpio_ram_request(&gc, pin) == (vcc ? 0 : -EPERM));
            assert(requests == (vcc ? 1 : 0));
#if HAS_KEY_INPUT
            assert(samsung_gpio_ram_key_input(&gc, pin) == -EPERM);
#endif
            writes = 0;
            assert(samsung_gpio_ram_high(&gc, pin, 0) == -EPERM);
            assert(samsung_gpio_ram_high(&gc, pin, 2) == -EPERM);
            assert(!writes);
            level = -EAGAIN;
            assert(samsung_gpio_ram_high(&gc, pin, 1) == (vcc ? -EAGAIN : -EPERM));
            assert(!writes);
            level = 0;
            assert(samsung_gpio_ram_high(&gc, pin, 1) == (vcc ? -EIO : -EPERM));
            level = 1;
            assert(samsung_gpio_ram_high(&gc, pin, 1) == (vcc ? 0 : -EPERM));
            assert(writes == (vcc ? 2 : 0));
        }
    }
    check_touch_request();
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "test"
    profiles = [[]]
    if has_consumer:
        profiles.append(["-DCONFIG_SHIBA_RAM_TOUCH_CONSUMER=1"])
    for flags in profiles:
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", f"-DHAS_KEY_INPUT={int(has_keys)}", *flags,
                        "-x", "c", "-", "-o", exe],
                       input="\n".join([model, types[0], guard[0], gpio[0], test]), text=True, check=True)
        subprocess.run([exe], check=True)

if has_consumer:
    print("Both profiles preserved the UFS policy. Only the touch consumer could claim gpp21-2 as-is.")
else:
    print("UFS GPIO policy passed without the touch consumer.")
