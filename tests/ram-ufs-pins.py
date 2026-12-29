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
reset = re.search(r"static bool shiba_ram_reset_line\(.*?\n\}\n#endif\n\n"
                  r"static bool shiba_ram_reset_read\(.*?\n\}",
                  (source / "pinctrl-samsung.c").read_text(), re.S)
if "--require-reset" in sys.argv[2:] and not reset:
    raise SystemExit("Missing RAM reset drive policy")
release = "samsung_gpio_ram_set_reset" in gpio[0]
touch_irq = "shiba_ram_touch_bank(bank)" in (source / "pinctrl-samsung.c").read_text()
if "--require-release" in sys.argv[2:] and not release:
    raise SystemExit("Missing RAM reset release policy")

model = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdlib.h>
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
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
#define GPIO_LINE_DIRECTION_OUT 0
#define GPIO_LINE_DIRECTION_IN 1
static int direction, result, checks, deny_at;
static bool shiba_ram_acpm_ready(unsigned int step)
{
    assert(step == 0);
    return ++checks != deny_at;
}
static int samsung_gpio_get_direction(struct gpio_chip *gc, unsigned offset)
{
    assert(!strcmp(gc->label, "gpp21") && offset == 2);
    return direction;
}
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
static int target = -1, sets;
static bool shiba_ram_touch_drive(int value)
{
    assert(value == 0 || value == 1);
    if (target != value)
        return false;
    target = -1;
    return true;
}
static int samsung_gpio_set(struct gpio_chip *gc, unsigned offset, int value)
{
    assert(!strcmp(dev_name(gc->parent), "10c40000.pinctrl"));
    assert(!strcmp(gc->label, "gpp21") && gc->ngpio == 8 && offset == 2);
    assert(target == -1 && !direction && (!value || !level));
    sets++;
    level = value;
    return result;
}
#endif
#endif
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
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
    if (!strcmp(gc->label, "gpp21") && offset == 2)
        return level;
#endif
    assert(!strcmp(gc->label, "gpp0") && offset == 1);
    return level;
}
static int samsung_gpio_direction_output(struct gpio_chip *gc, unsigned offset, int value)
{
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
    if (!strcmp(gc->label, "gpp21")) {
        assert(!strcmp(dev_name(gc->parent), "10c40000.pinctrl") && gc->ngpio == 8);
        assert(offset == 2 && value == 0);
        writes++;
        return result;
    }
#endif
    assert(!strcmp(gc->label, "gpp0") && offset == 1 && value == 1);
    ++writes;
    return 0;
}
#define pr_info(...) ((void)0)
struct driver { struct device *dev; };
struct samsung_pin_bank {
    struct driver *drvdata;
    const char *name;
    u32 nr_pins;
    struct gpio_chip gpio_chip;
};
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
#if HAS_RESET
            struct samsung_pin_bank bank = { .gpio_chip = gc };
            for (u32 type = 0; type <= PINCFG_TYPE_NUM; type++) {
                assert(!shiba_ram_reset_read(&bank, pin, type, true));
                bool read = false;
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
                read = allowed && type == PINCFG_TYPE_FUNC;
#endif
                assert(shiba_ram_reset_read(&bank, pin, type, false) == read);
            }
#endif
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
            for (int v = -1; v <= 2; v++)
                if (!allowed || v)
                    assert(samsung_gpio_ram_assert_reset(&gc, pin, v) == -EPERM);
#endif
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
            for (int v = -1; v <= 2; v++) {
                target = v;
                if (!allowed || v < 0 || v > 1) {
                    assert(samsung_gpio_ram_set_reset(&gc, pin, v) == -EPERM);
                    assert(target == v);
                }
            }
            target = -1;
            assert(!sets);
#endif
            assert(!writes);
        }
    }
}

int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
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
#ifdef CONFIG_SHIBA_RAM_TOUCH_IRQ
    dev.name = "15060000.pinctrl";
    struct gpio_chip touch = { &dev, "gpn0", 1 };
    requests = writes = sets = 0;
    assert(samsung_gpio_ram_request(&touch, 0) == -EPERM);
    assert(samsung_gpio_ram_key_input(&touch, 0) == -EPERM);
    for (int value = 0; value <= 1; ++value) {
        target = value;
        assert(samsung_gpio_ram_high(&touch, 0, value) == -EPERM);
        assert(samsung_gpio_ram_assert_reset(&touch, 0, value) == -EPERM);
        assert(samsung_gpio_ram_set_reset(&touch, 0, value) == -EPERM);
        assert(target == value && !requests && !writes && !sets);
    }
    target = -1;
#endif
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
    assert(argc == 2 && !checks && !writes);
    int fault = atoi(argv[1]);
    dev.name = "10c40000.pinctrl";
    struct gpio_chip reset = { &dev, "gpp21", 8 };
    direction = fault == 1 ? 1 : fault == 2 ? -EOPNOTSUPP : fault == 3 ? 2 : 0;
    level = fault == 4 ? 1 : fault == 5 ? -EINVAL : 0;
    deny_at = fault == 6 ? 1 : fault == 7 ? 2 : 0;
    result = fault == 8 ? -EAGAIN : 0;
    int expected = fault == 6 ? -EPERM : fault == 8 ? -EAGAIN : fault > 1 ? -EIO : 0;
    assert(samsung_gpio_ram_assert_reset(&reset, 2, 0) == expected);
    assert(writes == (fault < 2 || fault == 8));
    if (fault != 6)
        assert(samsung_gpio_ram_assert_reset(&reset, 2, 0) == -EPERM);
    assert(writes == (fault < 2 || fault == 8));
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
    for (int v = 0; v <= 1; v++) {
        for (direction = -1; direction <= 2; direction++) {
            for (int raw = -1; raw <= 1; raw++) {
                level = raw;
                sets = 0;
                target = !v;
                assert(samsung_gpio_ram_set_reset(&reset, 2, v) == -EPERM);
                target = v;
                bool valid = direction == 0 && (!v || !raw);
                assert(samsung_gpio_ram_set_reset(&reset, 2, v) == (valid ? result : -EIO));
                assert(target == -1 && sets == valid);
                assert(samsung_gpio_ram_set_reset(&reset, 2, v) == -EPERM);
            }
        }
    }
#endif
#endif
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "test"
    profiles = [[]]
    if has_consumer:
        profiles.append(["-DCONFIG_SHIBA_RAM_TOUCH_CONSUMER=1"])
    if reset:
        profiles.append(profiles[-1] + ["-DCONFIG_SHIBA_RAM_TOUCH_RESET=1"])
    if release:
        profiles.append(profiles[-1] + ["-DCONFIG_SHIBA_RAM_TOUCH_RELEASE=1"])
    if touch_irq:
        profiles.append(profiles[-1] + ["-DCONFIG_SHIBA_RAM_TOUCH_IRQ=1"])
    helpers = "#ifdef CONFIG_SHIBA_RAM_TOUCH_CONSUMER\n" + reset[0] if reset else ""
    for flags in profiles:
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                        "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", f"-DHAS_KEY_INPUT={int(has_keys)}", *flags,
                        f"-DHAS_RESET={int(bool(reset))}", "-x", "c", "-", "-o", exe],
                       input="\n".join([model, types[0], guard[0], helpers, gpio[0], test]),
                       text=True, check=True)
        for fault in range(9 if len(flags) >= 2 else 1):
            subprocess.run([exe, str(fault)], check=True)

if release:
    print("UFS and reset policy passed, including level, direction and single-use release checks.")
elif reset:
    print("UFS and reset GPIO guards passed, including one-shot assertion and eight variants.")
elif has_consumer:
    print("Both profiles preserved the UFS policy. Only the touch consumer could claim gpp21-2 as-is.")
else:
    print("UFS GPIO policy passed without the touch consumer.")
