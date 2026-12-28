#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the RAM key GPIO and IRQ policy with the public pin map."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile

linux = Path(sys.argv[1])
fixture = (Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "fixtures/zuma-pinctrl.json")
pins = json.loads(fixture.read_text())
source = linux / "drivers/pinctrl/samsung"
samsung = (source / "pinctrl-samsung.c").read_text()
header = (source / "pinctrl-samsung.h").read_text()
exynos = (source / "pinctrl-exynos.c").read_text()
idle = (linux / "drivers/soc/samsung/shiba-ram-s2idle.c").read_text()


def function(text, name):
    match = re.search(r"^static [^\n]+\b" + name + r"\(.*?^}", text, re.S | re.M)
    assert match, name
    return match[0]


groups = {p["name"]: p["pins"] for p in pins["stock_pin_groups"] if p["alias"] == 0}
keys = {groups[name][0] for name in ("key-power", "key-volup", "key-voldown")}
assert keys == {"gpa4-0", "gpa4-1", "gpa6-2"}
fixture_lines = []
for bank in pins["banks"]:
    name = bank["name"]
    width = bank["pins"]
    allowed = sum(1 << i for i in range(width) if f"{name}-{i}" in keys)
    fixture_lines.append(f'    check("{name}", {width}, {allowed});')

code = """
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <string.h>
#define BIT(n) (1UL << (n))
#define IS_ENABLED(x) (x)
#define EINT_TYPE_WKUP 1
#define CONFIG_SHIBA_RAM_UFS_TEST 0
#define CONFIG_SHIBA_RAM_WLAN_COMPARE 0
#define MAX_ATTEMPTS 3
#define WRITE_ONCE(a,b) (a) = (b)
typedef unsigned int u32;
typedef unsigned long irq_hw_number_t;
struct device { const char *name, *of_node; };
struct drv { struct device *dev; };
struct irq_chip { int chip; };
struct samsung_pin_bank {
    const char *name;
    unsigned int nr_pins, eint_type;
    struct drv *drvdata;
    struct irq_chip *irq_chip;
};
struct gpio_chip {
    struct device *parent;
    const char *label;
    unsigned int ngpio;
    struct samsung_pin_bank *data;
};
struct irq_domain { struct samsung_pin_bank *host_data; };
#define dev_name(dev) ((dev)->name)
#define of_device_is_compatible(n, s) (!strcmp((n), (s)))
#define gpiochip_get_data(gc) ((gc)->data)
static unsigned int requests, inputs, irq_set;
#define gpiochip_generic_request(gc, i) (requests++, 0)
#define samsung_gpio_direction_input(gc, i) (inputs++, 0)
#define irq_set_chip_data(irq, b) ((void)(irq), irq_set++)
#define irq_set_chip_and_handler(irq, chip, handler) do { irq_set++; } while (0)
static int owner, attempts, current = 13;
static bool ram_window_open(void) { return true; }
"""
for text, names in (
    (header, ["shiba_ram_keys_ctrl", "shiba_ram_key_mask"]),
    (samsung, ["shiba_ram_vcc", "shiba_ram_key", "samsung_gpio_ram_request",
               "samsung_gpio_ram_key_input"]),
    (exynos, ["exynos_eint_irq_map"]),
    (idle, ["ram_begin"]),
):
    for name in names:
        code += function(text, name) + "\n"

code += """
static void check(const char *name, unsigned int width, unsigned int mask)
{
    struct device dev = { "154d0000.pinctrl", "google,zuma-pinctrl" };
    struct drv drv = { &dev };
    struct samsung_pin_bank bank = { name, width, EINT_TYPE_WKUP, &drv, NULL };
    struct gpio_chip gc = { &dev, name, width, &bank };
    struct irq_domain domain = { &bank };

    if (!CONFIG_SHIBA_RAM_SIDE_KEYS)
        mask = 0;
    assert(shiba_ram_key_mask(&bank) == mask);
    for (unsigned int i = 0; i < width + 1; i++) {
        bool permit = (mask & BIT(i)) != 0;
        requests = inputs = irq_set = 0;
        assert(samsung_gpio_ram_request(&gc, i) == (permit ? 0 : -EPERM));
        assert(samsung_gpio_ram_key_input(&gc, i) == (permit ? 0 : -EPERM));
        assert(requests == permit && inputs == permit);
        if (CONFIG_SHIBA_RAM_SIDE_KEYS) {
            assert(exynos_eint_irq_map(&domain, 1, i) == (permit ? 0 : -EPERM));
            assert(irq_set == 2 * permit);
        } else {
            /* The regular driver path retains its original IRQ policy. */
            assert(!exynos_eint_irq_map(&domain, 1, i) && irq_set == 2);
        }
    }
    bank.eint_type = 0;
    assert(!shiba_ram_key_mask(&bank));
    bank.eint_type = EINT_TYPE_WKUP;
    dev.name = "15060000.pinctrl";
    assert(!shiba_ram_key_mask(&bank));
    dev.name = "154d0000.pinctrl";
    dev.of_node = "google,gs101-pinctrl";
    assert(!shiba_ram_key_mask(&bank));
}
int main(void)
{
    int rc = ram_begin();
    assert(rc == (CONFIG_SHIBA_RAM_SIDE_KEYS ? -EBUSY : 0));
    assert(owner == (CONFIG_SHIBA_RAM_SIDE_KEYS ? 0 : current));
    check("gpa4", 3, 0);
    check("gpa6", 5, 0);
""" + "\n".join(fixture_lines) + """
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    test = Path(tmp) / "keys"
    for enabled in (0, 1):
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", f"-DCONFIG_SHIBA_RAM_SIDE_KEYS={enabled}",
                        "-x", "c", "-", "-o", test], input=code, text=True, check=True)
        subprocess.run([test], check=True)
print(f"Side key policy passed across {len(fixture_lines)} banks with and without RAM keys.")
