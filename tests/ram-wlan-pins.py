#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the Shiba RAM PCIe pin policy against a synthetic GPH3 bank."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile


provider = Path(sys.argv[1]) / "drivers/pinctrl/samsung"
source = (provider / "pinctrl-samsung.c").read_text()
header = (provider / "pinctrl-samsung.h").read_text()


def function(name):
    match = re.search(r"^static (?:int|bool) " + name + r"\([^;]*?\n\{.*?\n\}",
                      source, re.M | re.S)
    assert match, name
    return match[0]


model = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <string.h>
typedef unsigned int u32;
#define ARRAY_SIZE(a) (sizeof(a)/sizeof(*(a)))
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_WLAN_PHY_TEST 1
static bool CONFIG_SHIBA_RAM_WLAN_TEST, CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP;
#define dev_name(dev) ((dev)->name)
struct device { const char *name; };
struct gpio_chip {
    int (*request)(struct gpio_chip *, unsigned int);
    int (*direction_input)(struct gpio_chip *, unsigned int);
    int (*direction_output)(struct gpio_chip *, unsigned int, int);
    int (*set)(struct gpio_chip *, unsigned int, int);
    void *set_config;
};
struct driver { struct device *dev; };
struct samsung_pin_bank_type { u32 reg_offset[1], fld_width[1]; };
struct samsung_pin_bank {
    struct driver *drvdata;
    const char *name;
    u32 nr_pins;
    struct samsung_pin_bank_type *type;
    void *pctl_base;
    u32 pctl_offset;
};
static struct samsung_pin_bank *bank;
static unsigned int mux;
static bool drop;
#define __iomem
#define gpiochip_get_data(gc) bank_model(gc)
static struct samsung_pin_bank *bank_model(struct gpio_chip *gc)
{
    assert(gc);
    return bank;
}
#define readl(reg) (*(u32 *)(reg))
#define writel(value, reg) do { if (!drop) *(u32 *)(reg) = (value); } while (0)
"""

operations = r"""
static int requests, changes;
static int gpiochip_generic_request(struct gpio_chip *gc, unsigned int pin)
{
    assert(gc && (pin == 0 || pin == 1 || pin == 4));
    requests++;
    return 0;
}
static int samsung_gpio_direction_input(struct gpio_chip *gc, unsigned int pin)
{
    assert(pin == 0 || pin == 4);
    changes++;
    return samsung_gpio_set_direction(gc, pin, true);
}
static int samsung_gpio_direction_output(struct gpio_chip *gc, unsigned int pin, int level)
{
    assert((pin == 0 && !level) || (pin == 4 && (level == 0 || level == 1)));
    changes++;
    return samsung_gpio_set_direction(gc, pin, false);
}
static int samsung_gpio_set(struct gpio_chip *gc, unsigned int pin, int level)
{
    assert(gc && !pin && (level == 0 || level == 1));
    changes++;
    return 0;
}
/* WLAN profiles do not include side keys, touch or USB-C IRQs. */
#define shiba_ram_key_mask(bank) 0U
#define shiba_ram_touch_bank(bank) false
#define shiba_ram_tcpm_bank(bank) false
#define samsung_gpio_ram_key_input NULL
/* Non-WLAN banks retain the existing VCC-only callbacks. */
static int samsung_gpio_ram_request(struct gpio_chip *gc, unsigned int pin)
{
    assert(gc && pin < 6);
    return -EPERM;
}
static int samsung_gpio_ram_high(struct gpio_chip *gc, unsigned int pin, int value)
{
    assert(gc && pin < 6 && value >= -1 && value <= 2);
    return -EPERM;
}
"""

test = r"""
static void exercise(unsigned int variant)
{
    struct device dev = { variant & 1 ? "13060000.pinctrl" : "13040000.pinctrl" };
    struct driver driver = { &dev };
    struct samsung_pin_bank_type type = { {0}, {4} };
    struct samsung_pin_bank candidate = {
        &driver, variant & 2 ? "gph5" : "gph3", variant & 4 ? 5 : 6, &type, &mux, 0
    };
    struct gpio_chip chip = {0};
    struct gpio_chip *gc = &chip;
    CONFIG_SHIBA_RAM_WLAN_TEST = !(variant & 8);
    CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP = !(variant & 16);
    bank = &candidate;
    requests = changes = 0;
    /* REGISTER */
    assert(!gc->set_config);
    unsigned int reads = 0, writes = 0;
    for (u32 pin = 0; pin < 6; pin++) {
        bool claim = !variant && (pin == 0 || pin == 1 || pin == 4);
        assert(gc->request(gc, pin) == (claim ? 0 : -EPERM));
        for (int value = -1; value <= 2; value++) {
            bool output = !variant && ((!pin && !value) ||
                                       (pin == 4 && (value == 0 || value == 1)));
            bool set = !variant && !pin && (value == 0 || value == 1);
            assert(gc->direction_output(gc, pin, value) == (output ? 0 : -EPERM));
            assert(gc->set(gc, pin, value) == (set ? 0 : -EPERM));
        }
        if (variant)
            assert(!gc->direction_input);
        else
            assert(gc->direction_input(gc, pin) == ((!pin || pin == 4) ? 0 : -EPERM));
        for (u32 t = 0; t <= PINCFG_TYPE_NUM; t++) {
            bool read = shiba_ram_wlan_pin(bank, pin, t, false, 0);
            reads += read;
            for (u32 v = 0; v < 16; v++) {
                if (!shiba_ram_wlan_pin(bank, pin, t, true, v))
                    continue;
                assert(!variant && read);
                assert((pin == 1 && t == PINCFG_TYPE_FUNC && (v == 0 || v == 2)) ||
                       (pin == 1 && t == PINCFG_TYPE_PUD && (v == 1 || v == 3)) ||
                       (pin == 4 && t == PINCFG_TYPE_PUD && (v == 0 || v == 1)) ||
                       (pin <= 1 && t == PINCFG_TYPE_DRV && (v == 0 || v == 3)));
                writes++;
            }
        }
        assert(shiba_ram_wlan_pin(bank, pin, PINCFG_TYPE_FUNC, false, 0) == claim);
    }
    assert(requests == (variant ? 0 : 3) && changes == (variant ? 0 : 7));
    assert(reads == (variant ? 0 : 7) && writes == (variant ? 0 : 10));
    assert(mux == 0xa5f0aaa0);
    if (!variant) {
        drop = true;
        assert(gc->direction_output(gc, 0, 0) == -EIO);
        drop = false;
        assert(gc->direction_output(gc, 0, 0) == 0);
        drop = true;
        assert(gc->direction_input(gc, 0) == -EIO);
        drop = false;
        assert(gc->direction_input(gc, 0) == 0 && mux == 0xa5f0aaa0);
    }
}
int main(void)
{
    mux = 0xa5f0aaa0;
    for (unsigned int i = 0; i < 32; i++)
        exercise(i);
}
"""

types = header[header.index("enum pincfg_type {"):header.index("/* Values for the pin PUD")]
start = source.index("static const struct shiba_pin_change {")
fields = source[start:source.index("};", start) + 2]
register = function("samsung_gpiolib_register")
register = register[register.index("gc->request = samsung_gpio_ram_request"):register.index("\n\t\t}")]
functions = [function("shiba_ram_wlan_" + name)
             for name in ("bank", "pin", "request", "input", "output", "set")]
program = "\n".join([model, types, fields, "#define CONFIG_SHIBA_RAM_UFS_TEST 1",
                     "#define samsung_zuma_ram_test(d) true", function("samsung_gpio_set_direction"),
                     operations, *functions, test.replace("/* REGISTER */", register)])
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "test"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Wno-sign-compare",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    "-x", "c", "-", "-o", exe], input=program, text=True, check=True)
    subprocess.run([exe], check=True)

print("32 variants checked GPH3 claims, direction readbacks, raw levels and CLKREQ fields.")
