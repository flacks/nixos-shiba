#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise RAM key GPIO and IRQ policy with and without UFS VCC."""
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
assert any(bank["name"] == "gpp0" and bank["pins"] == 5 for bank in pins["banks"])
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
#define CONFIG_SHIBA_RAM_WLAN_COMPARE 0
#define CONFIG_SHIBA_RAM_SPI_HOST 0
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
static unsigned int requests, inputs, outputs, reads, irq_set;
#define gpiochip_generic_request(gc, i) (requests++, 0)
#define samsung_gpio_direction_input(gc, i) (inputs++, 0)
#define samsung_gpio_get(gc, i) (reads++, 1)
#define samsung_gpio_direction_output(gc, i, v) (assert((v) == 1), outputs++, 0)
#define pr_info(...) ((void)0)
#define irq_set_chip_data(irq, b) ((void)(irq), irq_set++)
#define irq_set_chip_and_handler(irq, chip, handler) do { irq_set++; } while (0)
static struct task_struct { int pid; } init = {1}, *current = &init, *owner;
static unsigned int attempts;
#ifdef CONFIG_SHIBA_RAM_KEY_WAKE
static unsigned int wakes, key_irq;
#define ktime_get_boottime_seconds() 1U
#endif
static bool ram_window_open(void) { return true; }
"""
if "static bool ram_power_attempt(" in idle:
    code += "#ifdef CONFIG_SHIBA_RAM_KEY_WAKE\n" + function(idle, "ram_power_attempt") + "\n#endif\n"
for text, names in (
    (header, ["shiba_ram_keys_ctrl", "shiba_ram_key_mask"]),
    (samsung, ["shiba_ram_vcc", "shiba_ram_key", "samsung_gpio_ram_request",
               "samsung_gpio_ram_key_input", "samsung_gpio_ram_high"]),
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
        requests = inputs = outputs = reads = irq_set = 0;
        assert(samsung_gpio_ram_request(&gc, i) == (permit ? 0 : -EPERM));
        assert(samsung_gpio_ram_key_input(&gc, i) == (permit ? 0 : -EPERM));
        assert(samsung_gpio_ram_high(&gc, i, 1) == -EPERM);
        assert(!outputs && !reads);
        assert(requests == permit && inputs == permit);
        if (CONFIG_SHIBA_RAM_SIDE_KEYS) {
            assert(exynos_eint_irq_map(&domain, 1, i) == (permit ? 0 : -EPERM));
            assert(irq_set == 2 * permit);
        } else {
            /* The regular driver path retains its original IRQ policy. */
            assert(!exynos_eint_irq_map(&domain, 1, i) && irq_set == 2);
        }
    }
    /* The VCC controller gets no key input even with a matching ALIVE
     * bank name. Only GPP0-1 may be requested and driven high.
     */
    dev.name = "10840000.pinctrl";
    assert(!shiba_ram_key_mask(&bank));
    for (unsigned int i = 0; i <= width; i++) {
        bool vcc = CONFIG_SHIBA_RAM_UFS_TEST && !strcmp(name, "gpp0") && width == 5 && i == 1;
        requests = inputs = outputs = reads = 0;
        assert(samsung_gpio_ram_request(&gc, i) == (vcc ? 0 : -EPERM));
        assert(samsung_gpio_ram_key_input(&gc, i) == -EPERM);
        assert(samsung_gpio_ram_high(&gc, i, 0) == -EPERM);
        assert(samsung_gpio_ram_high(&gc, i, 1) == (vcc ? 0 : -EPERM));
        assert(requests == vcc && !inputs && outputs == vcc && reads == 2 * vcc);
    }
    dev.name = "154d0000.pinctrl";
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
#ifdef CONFIG_SHIBA_RAM_KEY_WAKE
    assert(!rc && owner == current);
#else
    assert(rc == (CONFIG_SHIBA_RAM_SIDE_KEYS ? -EBUSY : 0));
    assert(owner == (CONFIG_SHIBA_RAM_SIDE_KEYS ? NULL : current));
#endif
    check("gpa4", 3, 0);
    check("gpa6", 5, 0);
""" + "\n".join(fixture_lines) + """
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    test = Path(tmp) / "keys"
    for enabled, wake, ufs in ((0, 0, 0), (0, 0, 1), (1, 0, 0), (1, 1, 0), (1, 1, 1)):
        flags = [f"-DCONFIG_SHIBA_RAM_SIDE_KEYS={enabled}", f"-DCONFIG_SHIBA_RAM_UFS_TEST={ufs}"]
        if wake:
            flags.append("-DCONFIG_SHIBA_RAM_KEY_WAKE=1")
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", *flags,
                        "-x", "c", "-", "-o", test], input=code, text=True, check=True)
        subprocess.run([test], check=True)
print(f"Key and UFS policies passed across {len(fixture_lines)} banks in five RAM configurations.")
