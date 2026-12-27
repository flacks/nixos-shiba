#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run Samsung GPIO range addition and failed-probe cleanup with partial banks."""

from pathlib import Path
import subprocess
import sys
import tempfile


source = (Path(sys.argv[1]) / "drivers/pinctrl/samsung/pinctrl-samsung.c").read_text()


def function(name):
    start = source.index(f"static int {name}(")
    return source[start:source.index("\n}", start) + 2]


prefix = r"""
#include <assert.h>
#include <stdbool.h>

struct platform_device;
struct gpio_chip { struct samsung_pin_bank *bank; unsigned int base; };
struct range {
    struct gpio_chip *gc;
    const char *name;
    unsigned int id, pin_base, base, npins;
    bool linked;
};
struct samsung_pin_bank {
    struct gpio_chip gpio_chip;
    struct range grange;
    struct samsung_pinctrl_drv_data *drvdata;
    const char *name;
    unsigned int id, pin_base, nr_pins;
};
struct samsung_pinctrl_drv_data { struct samsung_pin_bank *pin_banks; int nr_banks; };
#define gpiochip_get_data(gc) ((gc)->bank)
#define pinctrl_add_gpio_range(dev, range) ((range)->linked = true)
#define pinctrl_remove_gpio_range(dev, range) (assert((range)->linked), (range)->linked = false)
"""

cases = r"""
int main(void)
{
    for (unsigned int mask = 0; mask < 256; mask++) {
        struct samsung_pin_bank banks[8] = {0};
        struct samsung_pinctrl_drv_data d = {banks, 8};

        for (int i = 0; i < d.nr_banks; i++) {
            banks[i].gpio_chip.bank = &banks[i];
            if (mask & (1U << i))
                assert(samsung_add_pin_ranges(&banks[i].gpio_chip) == 0);
        }
        assert(samsung_pinctrl_unregister(0, &d) == 0);
        for (int i = 0; i < d.nr_banks; i++)
            assert(!banks[i].grange.linked);
    }
}
"""

with tempfile.TemporaryDirectory() as directory:
    exe = Path(directory) / "ranges"
    code = "\n".join([prefix, function("samsung_add_pin_ranges"),
                      function("samsung_pinctrl_unregister"), cases])
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-x", "c",
                    "-", "-o", exe], input=code, text=True, check=True)
    subprocess.run([exe], check=True)
print("All 256 partial GPIO range sets unwound cleanly.")
