#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the RAM storage pin policy against a model of the HSI2 controller."""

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
static int level, writes;
static int gpiochip_generic_request(struct gpio_chip *gc, unsigned offset)
{
    assert(!strcmp(gc->label, "gpp0") && offset == 1);
    return 0;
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
            assert(samsung_gpio_ram_request(&gc, pin) == (vcc ? 0 : -EPERM));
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
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "test"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", f"-DHAS_KEY_INPUT={int(has_keys)}",
                    "-x", "c", "-", "-o", exe],
                   input="\n".join([model, types[0], guard[0], gpio[0], test]), text=True, check=True)
    subprocess.run([exe], check=True)

print("16 variants allowed only the nine UFS pin settings and the active-high VCC line.")
