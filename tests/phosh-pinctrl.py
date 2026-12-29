#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check Zuma debugfs and the Phosh late PM callbacks without hardware."""

import argparse
import os
from pathlib import Path
import resource
import runpy
import shlex
import subprocess
import tempfile


def extract(kernel):
    source = (kernel / "drivers/pinctrl/samsung/pinctrl-samsung.c").read_text()
    guard = "#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST"
    compact = "".join(source.split())
    assert ".pin_dbg_show=samsung_pin_dbg_show," in compact
    assert "SET_LATE_SYSTEM_SLEEP_PM_OPS(samsung_pinctrl_suspend,samsung_pinctrl_resume)" in compact
    assert ".pm=&samsung_pinctrl_pm_ops," in compact

    def section(start, end="\n}"):
        i = source.index(start)
        return source[i:source.index(end, i) + len(end)] + "\n"

    def guarded(name):
        pos = source.index(name)
        return source[source.rindex(guard, 0, pos):source.index("\n#endif", pos) + len("\n#endif")] + "\n"

    # Keep the real early returns. Stub the generic bank and clock accesses.
    code = section("static const char * const reg_names[]")
    code += guarded("static int samsung_zuma_retain(")
    for phase in ("suspend", "resume"):
        name = "samsung_pinctrl_" + phase
        body = section("static int __maybe_unused " + name + "(")
        code += f"static int {name}(struct device *dev)\n{{\n"
        code += body[body.index(guard):body.index("\n#endif") + len("\n#endif")]
        code += "\n    return -EOPNOTSUPP;\n}\n"
    return code + guarded("bool shiba_pinctrl_callback(")


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <string.h>

typedef unsigned char u8;
struct node { const char *compatible; int alias; };
struct device {
    const char *name;
    struct node *of_node;
    struct samsung_pinctrl_drv_data *data;
    const void *driver;
};
struct samsung_pinctrl_drv_data {
    struct device *dev;
    unsigned nr_banks, nr_pins;
    bool retention_ctrl, suspend, resume;
};
struct pinctrl_dev { struct samsung_pinctrl_drv_data *data; };
struct seq_file { unsigned fields; };
static struct { int driver; } samsung_pinctrl_driver;
static unsigned reads;
#define ARRAY_SIZE(v) (sizeof(v) / sizeof((v)[0]))
#define IS_ENABLED(v) (v)
#define dev_name(d) ((d)->name)
#define dev_get_drvdata(d) ((d)->data)
#define pinctrl_dev_get_drvdata dev_get_drvdata
#define of_device_is_compatible(n, s) (!strcmp((n)->compatible, s))
#define of_machine_is_compatible(s) (!strcmp(machine, s))
#define of_alias_get_id(n, s) (!strcmp(s, "pinctrl") ? (n)->alias : -1)
enum pincfg_type { PINCFG_FIRST, PINCFG_TYPE_NUM = 6 };
#define PINCFG_PACK(t, v) (t)
#define PINCFG_UNPACK_VALUE(c) (c)
static int samsung_pinconf_get(struct pinctrl_dev *p, unsigned pin, unsigned long *cfg)
{
    assert(pin < p->data->nr_pins && *cfg < PINCFG_TYPE_NUM);
    reads++;
    return 0;
}
static void seq_printf(struct seq_file *s, const char *fmt, ...) { s->fields++; }

#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
static const char *machine = "google,ZUMA SHIBA";
static struct device *expected;
static bool direction;
static int calls, result;
static int shiba_dpm_pinctrl(struct device *dev, bool resume)
{
    assert(dev == expected && resume == direction);
    calls++;
    return result;
}
#endif

#include "driver.h"
static const struct { const char *name; int banks, pins; } providers[] = {
#include "providers.h"
};

int main(void)
{
    for (int id = 0; id < 13; id++) {
        struct node node = { "google,zuma-pinctrl", id };
        struct samsung_pinctrl_drv_data d = { .nr_banks = providers[id].banks,
                                              .nr_pins = providers[id].pins };
        struct device dev = { providers[id].name, &node, &d, &samsung_pinctrl_driver.driver };
        struct pinctrl_dev p = { &d };
        struct seq_file s = { 0 };
        d.dev = &dev;
        reads = 0;
        for (unsigned pin = 0; pin < d.nr_pins; pin++)
            samsung_pin_dbg_show(&p, &s, pin);
        assert(reads == (CONFIG_PINCTRL_ZUMA ? 0 : d.nr_pins * PINCFG_TYPE_NUM));
        assert(s.fields == reads);
        node.compatible = "samsung,exynos850-pinctrl";
        reads = 0;
        samsung_pin_dbg_show(&p, &s, 0);
        assert(reads == PINCFG_TYPE_NUM);
        node.compatible = "google,zuma-pinctrl";

        for (int resume = 0; resume <= 1; resume++) {
            int (*cb)(struct device *) = resume ? samsung_pinctrl_resume : samsung_pinctrl_suspend;
#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
            direction = resume;
            expected = &dev;
            assert(shiba_pinctrl_callback(&dev, cb, resume));
            assert(!shiba_pinctrl_callback(&dev, cb, !resume));
            assert(!shiba_pinctrl_callback(&dev, NULL, resume));
            assert(!shiba_pinctrl_callback(NULL, cb, resume));
            dev.driver = &dev;
            assert(!shiba_pinctrl_callback(&dev, cb, resume));
            dev.driver = &samsung_pinctrl_driver.driver;
            calls = result = 0;
            assert(cb(&dev) == 0 && calls == 1);
            result = -EBUSY;
            assert(cb(&dev) == -EBUSY && calls == 2);
#define REJECT(field, value) do { \
    __auto_type saved = (field); (field) = (value); \
    assert(cb(&dev) == -ENODEV && calls == 2); \
    (field) = saved; \
} while (0)
            REJECT(machine, "google,ZUMA HUSKY");
            REJECT(node.compatible, "samsung,exynos850-pinctrl");
            REJECT(node.alias, -1);
            REJECT(node.alias, 13);
            REJECT(node.alias, (id + 1) % 13);
            REJECT(dev.name, providers[(id + 1) % 13].name);
            REJECT(dev.data, NULL);
            REJECT(d.dev, NULL);
            REJECT(d.nr_banks, d.nr_banks + 1);
            REJECT(d.nr_pins, d.nr_pins + 1);
            REJECT(d.retention_ctrl, true);
            REJECT(d.suspend, true);
            REJECT(d.resume, true);
#else
            assert(cb(&dev) == -EOPNOTSUPP);
#endif
        }
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    helper = Path(__file__).resolve().parents[1] / "tools/shiba-ram-pins.py"
    providers = runpy.run_path(str(helper))["providers"]()
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "providers.h").write_text("".join(
            f'{{ "{name}", {len(banks)}, {sum(banks.values())} }},\n'
            for name, banks in providers.items()))
        (work / "driver.h").write_text(extract(args.kernel))
        for zuma, late in ((0, 0), (1, 0), (1, 1)):
            config = [f"-DCONFIG_PINCTRL_ZUMA={zuma}"]
            if late:
                config.append("-DCONFIG_SHIBA_PHOSH_LATE_TEST=1")
            binary = work / "model"
            subprocess.run([*cc, *flags, *config, "-I", work, "-x", "c", "-", "-o", binary],
                           input=MODEL, text=True, check=True)
            subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
