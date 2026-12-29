#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise RAM key GPIO, UFS VCC and dedicated runtime touch IRQ policy."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile

linux = Path(sys.argv[1])
args = [a for a in sys.argv[2:] if a != "--require-touch-irq"]
fixture = Path(args[0]) if args else Path(__file__).parent / "fixtures/zuma-pinctrl.json"
pins = json.loads(fixture.read_text())
source = linux / "drivers/pinctrl/samsung"
samsung = (source / "pinctrl-samsung.c").read_text()
header = (source / "pinctrl-samsung.h").read_text()
exynos = (source / "pinctrl-exynos.c").read_text()
idle = (linux / "drivers/soc/samsung/shiba-ram-s2idle.c").read_text()
touch = "shiba_ram_touch_eint(" in exynos
if "--require-touch-irq" in sys.argv[2:] and not touch:
    raise SystemExit("Missing RAM GPN0 interrupt policy")


def function(text, name):
    match = re.search(r"^static [^\n]+\b" + name + r"\(.*?^}", text, re.S | re.M)
    assert match, name
    return match[0]


groups = {p["name"]: p["pins"] for p in pins["stock_pin_groups"] if p["alias"] == 0}
keys = {groups[name][0] for name in ("key-power", "key-volup", "key-voldown")}
assert keys == {"gpa4-0", "gpa4-1", "gpa6-2"}
assert any(p["alias"] == 1 and p["name"] == "ts-irq" and p["pins"] == ["gpn0-0"]
           for p in pins["stock_pin_groups"])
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
struct samsung_pinctrl_drv_data {
    struct device *dev;
    unsigned nr_banks;
    struct samsung_pin_bank *pin_banks;
};
struct irq_chip { const char *name; };
struct exynos_irq_chip { struct irq_chip chip; unsigned eint_con; };
struct samsung_pin_bank {
    const char *name;
    unsigned int nr_pins, eint_type;
    struct samsung_pinctrl_drv_data *drvdata;
    struct exynos_irq_chip *irq_chip;
    struct irq_domain *irq_domain;
    struct device_node *fwnode;
    unsigned int *eint_base;
    unsigned int pctl_offset, eint_offset, eint_con_offset;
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
if touch:
    code += function(header, "shiba_ram_touch_ctrl") + "\n"
    code += function(header, "shiba_ram_touch_bank") + "\n"
    registration = function(samsung, "samsung_gpiolib_register")
    assert re.search(r"if \(shiba_ram_key_mask\(bank\) \|\| shiba_ram_touch_bank\(bank\)\)"
                     r"\s+gc->direction_input = samsung_gpio_ram_key_input;", registration)
    assert function(samsung, "samsung_pinctrl_probe").index("samsung_gpiolib_register(") < \
        function(samsung, "samsung_pinctrl_probe").index("providers_only && shiba_ram_touch_ctrl(dev)")
    assert "return shiba_ram_touch_eint(d, irq_chip);" in function(exynos, "exynos_eint_wkup_init_match")
    code += r"""
#if CONFIG_SHIBA_RAM_TOUCH_IRQ
#define __init
struct device_node { bool available, plain, extended; const char *name; unsigned routes; };
struct exynos_weint_data { unsigned irq; struct samsung_pin_bank *bank; };
struct irq_data { unsigned hwirq; struct samsung_pin_bank *bank; };
static struct exynos_weint_data chained;
static struct irq_domain domain;
static struct exynos_irq_chip copy;
static int parent, installed, handlers, writes;
static bool claimed, occupied, no_domain, no_data, no_chip;
#define to_of_node(n) (n)
#define of_device_is_available(n) ((n) && (n)->available)
#define of_node_name_eq(n, s) (!strcmp((n)->name, (s)))
#define of_property_present(n, s) (!strcmp((s), "interrupts") ? (n)->plain : (n)->extended)
#define of_irq_count(n) ((n)->routes)
#define of_irq_get(n, i) (assert((i) == 0), parent)
#define irq_has_action(irq) (claimed)
#define irq_get_handler_data(irq) (occupied)
#define devm_kzalloc(dev, n, flags) (no_data ? NULL : memset(&chained, 0, (n)))
#define devm_kmemdup(dev, data, n, flags) (no_chip ? NULL : memcpy(&copy, (data), (n)))
#define irq_domain_create_linear(node, n, ops, bank) \
    (assert((n) == 1), domain.host_data = (bank), no_domain ? NULL : &domain)
#define irq_set_chained_handler_and_data(irqno, func, ptr) do { \
    assert((irqno) == 71 && (ptr) == &chained && !strcmp(#func, "exynos_irq_eint0_15")); \
    ++installed; \
} while (0)
#define irq_data_get_irq_chip(irq) (&(irq)->bank->irq_chip->chip)
#define to_exynos_irq_chip(ptr) ((struct exynos_irq_chip *)(ptr))
#define irq_data_get_irq_chip_data(irq) ((irq)->bank)
#define IRQ_TYPE_EDGE_RISING 1
#define IRQ_TYPE_EDGE_FALLING 2
#define IRQ_TYPE_EDGE_BOTH 3
#define IRQ_TYPE_LEVEL_HIGH 4
#define IRQ_TYPE_LEVEL_LOW 8
#define EXYNOS_EINT_EDGE_RISING 3
#define EXYNOS_EINT_EDGE_FALLING 2
#define EXYNOS_EINT_EDGE_BOTH 4
#define EXYNOS_EINT_LEVEL_HIGH 1
#define EXYNOS_EINT_LEVEL_LOW 0
#define EXYNOS_EINT_CON_MASK 15
#define EXYNOS_EINT_CON_LEN 4
#define pr_err(...) ((void)0)
#define dev_err(...) ((void)0)
#define clk_enable(c) 0
#define clk_disable(c) ((void)0)
#define irq_set_handler_locked(d, handler) do { \
    assert(!strcmp(#handler, "handle_edge_irq")); ++handlers; \
} while (0)
#define readl(p) (*(p))
#define writel(v, p) do { ++writes; *(p) = (v); } while (0)
"""
    code += function(exynos, "shiba_ram_touch_eint") + "\n" + function(exynos, "exynos_irq_set_type")
    code += r"""
static void check_route(unsigned fault)
{
    struct device dev = { "15060000.pinctrl", "google,zuma-pinctrl" };
    struct samsung_pinctrl_drv_data d = { .dev = &dev, .nr_banks = 10 };
    struct device_node node = { true, true, false, "gpn0", 1 };
    unsigned int con = 0xabcdef07;
    struct samsung_pin_bank bank = {
        .drvdata = &d, .name = "gpn0", .nr_pins = 1, .eint_type = EINT_TYPE_WKUP,
        .fwnode = &node, .eint_base = &con,
    };
    struct exynos_irq_chip chip = {};
    d.pin_banks = &bank;
    if (fault == 1) d.nr_banks = 0;
    if (fault == 2) bank.name = "gpn1";
    if (fault == 3) bank.fwnode = NULL;
    if (fault == 4) node.available = false;
    if (fault == 5) node.name = "gpn1";
    if (fault == 6) node.plain = false;
    if (fault == 7) node.extended = true;
    if (fault == 8) node.routes = 2;
    if (fault == 9) node.routes = 0;
    parent = fault == 10 ? 0 : fault == 11 ? -517 : 71;
    occupied = fault == 12;
    claimed = fault == 13;
    no_data = fault == 14;
    no_chip = fault == 15;
    no_domain = fault == 16;
    installed = 0;
    int ret = shiba_ram_touch_eint(&d, &chip);
    if (fault) {
        assert(ret < 0 && !installed && !bank.irq_domain);
        if (fault == 11) assert(ret == -517);
        return;
    }
    assert(!ret && installed == 1 && bank.irq_domain == &domain && domain.host_data == &bank);
    assert(chained.bank == &bank && !chained.irq && bank.irq_chip == &copy);
    assert(!strcmp(copy.chip.name, "gpn0"));
    for (unsigned line = 0; line < 2; ++line) {
        struct irq_data irq = { line, &bank };
        for (unsigned type = 0; type < 16; ++type) {
            handlers = writes = 0;
            con = 0xabcdef07;
            bool allow = line == 0 && type == IRQ_TYPE_EDGE_FALLING;
            assert(exynos_irq_set_type(&irq, type) == (allow ? 0 : -EINVAL));
            assert(writes == allow && handlers == allow);
            assert(con == (allow ? 0xabcdef02 : 0xabcdef07));
        }
    }
}
#endif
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
    struct samsung_pinctrl_drv_data drv = { .dev = &dev };
    struct samsung_pin_bank bank = {
        .name = name, .nr_pins = width, .eint_type = EINT_TYPE_WKUP, .drvdata = &drv,
    };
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
#if CONFIG_SHIBA_RAM_TOUCH_IRQ
    bool touch_pin = !strcmp(name, "gpn0") && width == 1;
    assert(shiba_ram_touch_bank(&bank) == touch_pin);
    for (unsigned i = 0; i <= width; ++i) {
        bool permit = touch_pin && !i;
        requests = inputs = outputs = reads = irq_set = 0;
        assert(exynos_eint_irq_map(&domain, 1, i) == (permit ? 0 : -EPERM));
        assert(irq_set == 2 * permit);
        assert(samsung_gpio_ram_request(&gc, i) == -EPERM);
        assert(samsung_gpio_ram_key_input(&gc, i) == -EPERM);
        assert(samsung_gpio_ram_high(&gc, i, 1) == -EPERM);
        assert(!requests && !inputs && !outputs && !reads);
    }
    bank.eint_type = 0;
    assert(!shiba_ram_touch_bank(&bank) && exynos_eint_irq_map(&domain, 1, 0) == -EPERM);
    bank.eint_type = EINT_TYPE_WKUP;
    dev.of_node = "google,gs101-pinctrl";
    assert(!shiba_ram_touch_ctrl(&dev) && !shiba_ram_touch_bank(&bank));
#elif HAS_TOUCH_IRQ
    assert(!shiba_ram_touch_ctrl(&dev) && !shiba_ram_touch_bank(&bank));
#endif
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
    check("gpn0", 2, 0);
#if CONFIG_SHIBA_RAM_TOUCH_IRQ
    for (unsigned fault = 0; fault <= 16; ++fault)
        check_route(fault);
#endif
""" + "\n".join(fixture_lines) + """
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    test = Path(tmp) / "keys"
    profiles = [(0, 0, 0, 0), (0, 0, 1, 0), (1, 0, 0, 0), (1, 1, 0, 0), (1, 1, 1, 0)]
    if touch:
        profiles.append((1, 1, 1, 1))
    for enabled, wake, ufs, irq in profiles:
        flags = [f"-DCONFIG_SHIBA_RAM_SIDE_KEYS={enabled}", f"-DCONFIG_SHIBA_RAM_UFS_TEST={ufs}",
                 f"-DCONFIG_SHIBA_RAM_TOUCH_IRQ={irq}", f"-DHAS_TOUCH_IRQ={int(touch)}"]
        if wake:
            flags.append("-DCONFIG_SHIBA_RAM_KEY_WAKE=1")
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", *flags,
                        "-x", "c", "-", "-o", test], input=code, text=True, check=True)
        subprocess.run([test], check=True)
print(f"GPIO and IRQ policies passed across {len(fixture_lines)} banks in {len(profiles)} RAM profiles.")
