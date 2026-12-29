#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise RAM key GPIO, UFS VCC and dedicated touch and USB-C IRQ policy."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile

linux = Path(sys.argv[1])
args = [a for a in sys.argv[2:] if a not in ("--require-touch-irq", "--require-tcpm-irq",
                                              "--require-combined-irq")]
fixture = Path(args[0]) if args else Path(__file__).parent / "fixtures/zuma-pinctrl.json"
pins = json.loads(fixture.read_text())
source = linux / "drivers/pinctrl/samsung"
samsung = (source / "pinctrl-samsung.c").read_text()
header = (source / "pinctrl-samsung.h").read_text()
exynos = (source / "pinctrl-exynos.c").read_text()
idle = (linux / "drivers/soc/samsung/shiba-ram-s2idle.c").read_text()
touch = "shiba_ram_touch_eint(" in exynos
tcpm = "shiba_ram_tcpm_eint(" in exynos
combined = "shiba_ram_install_eints(" in exynos
if "--require-combined-irq" in sys.argv[2:] and not (combined and touch and tcpm):
    raise SystemExit("Missing combined RAM ALIVE interrupt policy")
if "--require-touch-irq" in sys.argv[2:] and not touch:
    raise SystemExit("Missing RAM GPN0 interrupt policy")
if "--require-tcpm-irq" in sys.argv[2:] and not tcpm:
    raise SystemExit("Missing RAM GPA8 interrupt policy")


def function(text, name):
    match = re.search(r"^static [^\n]+\b" + name + r"\(.*?^}", text, re.S | re.M)
    assert match, name
    return match[0]


groups = {p["name"]: p["pins"] for p in pins["stock_pin_groups"] if p["alias"] == 0}
keys = {groups[name][0] for name in ("key-power", "key-volup", "key-voldown")}
assert keys == {"gpa4-0", "gpa4-1", "gpa6-2"}
if tcpm:
    assert groups["usb-pd-irq"] == ["gpa8-3"]
    assert any(p["name"] == "gpa8" and p["pins"] == 4 and p["group"] == "alive" and p["kind"] == "W"
               for p in pins["banks"])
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
code += function(header, "shiba_ram_keys_ctrl") + "\n"
code += function(header, "shiba_ram_key_mask") + "\n"
if touch:
    code += function(header, "shiba_ram_touch_ctrl") + "\n"
    code += function(header, "shiba_ram_touch_bank") + "\n"
    if tcpm:
        code += function(header, "shiba_ram_tcpm_ctrl") + "\n"
        code += function(header, "shiba_ram_tcpm_bank") + "\n"
    registration = " ".join(function(samsung, "samsung_gpiolib_register").split())
    probe = " ".join(function(samsung, "samsung_pinctrl_probe").split())
    setup = " ".join(function(exynos, "exynos_eint_wkup_init_match").split())
    inputs = "shiba_ram_key_mask(bank) || shiba_ram_touch_bank(bank)"
    ctrl = "shiba_ram_touch_ctrl(dev)"
    if tcpm:
        inputs += " || shiba_ram_tcpm_bank(bank)"
        ctrl = f"({ctrl} || shiba_ram_tcpm_ctrl(dev))"
        early = probe[:probe.index("samsung_gpiolib_register(")]
        if combined:
            assert "(shiba_ram_keys_ctrl(dev) && !shiba_ram_tcpm_ctrl(dev))" in early
        else:
            assert "shiba_ram_tcpm_ctrl(dev)" not in early
        assert "if (shiba_ram_tcpm_ctrl(dev)) return shiba_ram_tcpm_eint(d, irq_chip);" in setup
    assert f"if ({inputs}) gc->direction_input = samsung_gpio_ram_key_input;" in registration
    assert probe.index("samsung_gpiolib_register(") < probe.index(f"providers_only && {ctrl}")
    assert "if (shiba_ram_touch_ctrl(dev)) return shiba_ram_touch_eint(d, irq_chip);" in setup
    code += r"""
#if CONFIG_SHIBA_RAM_TOUCH_IRQ || CONFIG_SHIBA_RAM_USB_TCPM
#define __init
#if CONFIG_SHIBA_RAM_USB_TCPM
#define ALERT_BANK "gpa8"
#define ALERT_WIDTH 4
#define ALERT_LINE 3
#define ALERT_TYPE IRQ_TYPE_LEVEL_LOW
#define ALERT_HANDLER "handle_level_irq"
#define ALERT_CON 0xabcd0f07
#define setup_route shiba_ram_tcpm_eint
#else
#define ALERT_BANK "gpn0"
#define ALERT_WIDTH 1
#define ALERT_LINE 0
#define ALERT_TYPE IRQ_TYPE_EDGE_FALLING
#define ALERT_HANDLER "handle_edge_irq"
#define ALERT_CON 0xabcdef02
#define setup_route shiba_ram_touch_eint
#endif
struct device_node { bool available, plain, extended; const char *name; unsigned routes; };
struct exynos_weint_data { unsigned irq; struct samsung_pin_bank *bank; };
struct irq_data { unsigned hwirq; struct samsung_pin_bank *bank; };
#if !HAS_COMBINED_IRQ
static struct exynos_weint_data chained;
static struct irq_domain domain;
static struct exynos_irq_chip copy;
#endif
static int parent, installed, handlers, writes;
static bool claimed, occupied, no_domain, no_data, no_chip;
#define to_of_node(n) (n)
#define of_device_is_available(n) ((n) && (n)->available)
#define of_node_name_eq(n, s) (!strcmp((n)->name, (s)))
#define of_property_present(n, s) (!strcmp((s), "interrupts") ? (n)->plain : (n)->extended)
#define of_irq_count(n) ((n)->routes)
#if !HAS_COMBINED_IRQ
#define of_irq_get(n, i) (assert((i) == ALERT_LINE), parent)
#endif
#define irq_has_action(irq) (claimed)
#define irq_get_handler_data(irq) (occupied)
#if !HAS_COMBINED_IRQ
#define devm_kzalloc(dev, n, flags) ((void)(dev), no_data ? NULL : memset(&chained, 0, (n)))
#define devm_kmemdup(dev, data, n, flags) (no_chip ? NULL : memcpy(&copy, (data), (n)))
#define irq_domain_create_linear(node, n, ops, bank) \
    (assert((n) == ALERT_WIDTH), domain.host_data = (bank), no_domain ? NULL : &domain)
#define irq_set_chained_handler_and_data(irqno, func, ptr) do { \
    assert((irqno) == 71 && (ptr) == &chained && !strcmp(#func, "exynos_irq_eint0_15")); \
    ++installed; \
} while (0)
#endif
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
    assert(!strcmp(#handler, shiba_ram_key_mask((d)->bank) ? "handle_edge_irq" : ALERT_HANDLER)); \
    ++handlers; \
} while (0)
#define readl(p) (*(p))
#define writel(v, p) do { ++writes; *(p) = (v); } while (0)
"""
    if tcpm:
        if combined:
            code += Path(__file__).with_name("ram-alive-irqs.c").read_text() + "\n"
            code += function(exynos, "shiba_ram_parent") + "\n"
            code += function(exynos, "shiba_ram_install_eints") + "\n"
        else:
            code += function(exynos, "shiba_ram_single_eint") + "\n"
        code += "#if CONFIG_SHIBA_RAM_USB_TCPM\n" + function(exynos, "shiba_ram_tcpm_eint") + "\n#else\n"
    code += function(exynos, "shiba_ram_touch_eint") + "\n"
    if tcpm:
        code += "#endif\n"
    code += function(exynos, "exynos_irq_set_type")
    code += r"""
static void check_route(unsigned fault)
{
    struct device dev = { CONFIG_SHIBA_RAM_USB_TCPM ? "154d0000.pinctrl" : "15060000.pinctrl",
                          "google,zuma-pinctrl" };
    struct samsung_pin_bank banks[2];
    struct samsung_pinctrl_drv_data d = { .dev = &dev, .nr_banks = 2, .pin_banks = banks };
    struct device_node node = { true, true, false, ALERT_BANK, ALERT_WIDTH };
    unsigned int con = 0xabcdef07;
    /* TCPM must skip another ALIVE bank. The touch bank is first on CUSTOM. */
    struct samsung_pin_bank *other = &banks[!CONFIG_SHIBA_RAM_USB_TCPM];
    *other = (struct samsung_pin_bank){
        .drvdata = &d, .name = "gpa7", .nr_pins = 4, .eint_type = EINT_TYPE_WKUP,
    };
    struct samsung_pin_bank *bank = &banks[CONFIG_SHIBA_RAM_USB_TCPM];
    *bank = (struct samsung_pin_bank){
        .drvdata = &d, .name = ALERT_BANK, .nr_pins = ALERT_WIDTH, .eint_type = EINT_TYPE_WKUP,
        .fwnode = &node, .eint_base = &con,
    };
    struct exynos_irq_chip chip = {};
    if (fault == 1) d.nr_banks = 0;
    if (fault == 2) bank->name = "gpn1";
    if (fault == 3) bank->fwnode = NULL;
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
    if (fault == 17) bank->nr_pins++;
    if (fault == 18) bank->eint_type = 0;
    if (fault == 19) dev.of_node = "google,gs101-pinctrl";
    installed = 0;
#if HAS_COMBINED_IRQ
    reset_routes();
#if CONFIG_SHIBA_RAM_USB_TCPM && CONFIG_SHIBA_RAM_SIDE_KEYS
    struct device_node power = { true, true, false, "gpa4", 2 };
    struct device_node volume = { true, true, false, "gpa6", 6 };
    struct samsung_pin_bank alive[] = {
        *other, *bank,
        { .drvdata = &d, .name = "gpa4", .nr_pins = 2, .eint_type = EINT_TYPE_WKUP,
          .fwnode = &power, .eint_base = &con },
        { .drvdata = &d, .name = "gpa6", .nr_pins = 6, .eint_type = EINT_TYPE_WKUP,
          .fwnode = &volume, .eint_base = &con },
    };
    d.pin_banks = alive;
    if (d.nr_banks) d.nr_banks = ARRAY_SIZE(alive);
    other = &alive[0];
    bank = &alive[1];
    if (fault == 20) power.routes--;
    if (fault == 21) volume.extended = true;
    if (fault == 22) duplicate = true;
    if (fault == 23) d.nr_banks--;
    if (fault == 24) fail_domain = 2;
    if (fault == 25) fail_domain = 3;
    if (fault == 26) fail_chip = 3;
#endif
#endif
    int ret = setup_route(&d, &chip);
    assert(!other->irq_domain && !other->irq_chip);
    if (fault) {
        assert(ret < 0 && !installed && !bank->irq_domain);
#if HAS_COMBINED_IRQ
        assert(!live_domains);
#endif
        if (fault == 11) assert(ret == -517);
        return;
    }
#if CONFIG_SHIBA_RAM_USB_TCPM && CONFIG_SHIBA_RAM_SIDE_KEYS
    assert(installed == 4 && live_domains == 3);
    assert(alive[2].irq_domain == &domains[1] && alive[3].irq_domain == &domains[2]);
    assert(installed_lines[1].bank == &alive[2] && !installed_lines[1].irq);
    assert(installed_lines[2].bank == &alive[2] && installed_lines[2].irq == 1);
    assert(installed_lines[3].bank == &alive[3] && installed_lines[3].irq == 2);
    for (int i = 1; i < 4; i++) {
        struct irq_data key = { installed_lines[i].irq, installed_lines[i].bank };
        handlers = writes = 0;
        assert(!exynos_irq_set_type(&key, IRQ_TYPE_EDGE_BOTH) && handlers == 1 && writes == 1);
    }
#else
    assert(installed == 1);
#endif
    assert(!ret && bank->irq_domain == &domain && domain.host_data == bank);
    assert(chained.bank == bank && chained.irq == ALERT_LINE && bank->irq_chip == &copy);
    assert(!strcmp(copy.chip.name, ALERT_BANK));
    other->irq_chip = &copy;
    other->eint_base = &con;
    struct irq_data wrong = { ALERT_LINE, other };
    handlers = writes = 0;
    assert(exynos_irq_set_type(&wrong, ALERT_TYPE) == -EINVAL && !handlers && !writes);
    for (unsigned line = 0; line <= ALERT_WIDTH; ++line) {
        struct irq_data irq = { line, bank };
        for (unsigned type = 0; type < 16; ++type) {
            handlers = writes = 0;
            con = 0xabcdef07;
            bool allow = line == ALERT_LINE && type == ALERT_TYPE;
            assert(exynos_irq_set_type(&irq, type) == (allow ? 0 : -EINVAL));
            assert(writes == allow && handlers == allow);
            assert(con == (allow ? ALERT_CON : 0xabcdef07));
        }
    }
}
#undef domain
#endif
"""
if "static bool ram_power_attempt(" in idle:
    code += "#ifdef CONFIG_SHIBA_RAM_KEY_WAKE\n" + function(idle, "ram_power_attempt") + "\n#endif\n"
for text, names in (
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
#if HAS_TCPM_IRQ
    bool tcpm_pin = CONFIG_SHIBA_RAM_USB_TCPM && width == 4 && !strcmp(name, "gpa8");
    assert(shiba_ram_tcpm_ctrl(&dev) == CONFIG_SHIBA_RAM_USB_TCPM);
    assert(shiba_ram_tcpm_bank(&bank) == tcpm_pin);
#endif
    for (unsigned int i = 0; i < width + 1; i++) {
        bool permit = (mask & BIT(i)) != 0;
        requests = inputs = outputs = reads = irq_set = 0;
        assert(samsung_gpio_ram_request(&gc, i) == (permit ? 0 : -EPERM));
        assert(samsung_gpio_ram_key_input(&gc, i) == (permit ? 0 : -EPERM));
        assert(samsung_gpio_ram_high(&gc, i, 1) == -EPERM);
        assert(!outputs && !reads);
        assert(requests == permit && inputs == permit);
#if CONFIG_SHIBA_RAM_USB_TCPM
        /* Only the interrupt may claim the alert pin. No GPIO consumer
         * may request or drive it or the three other pins in this bank. */
        bool alert = tcpm_pin && i == 3;
        assert(exynos_eint_irq_map(&domain, 1, i) == (alert || permit ? 0 : -EPERM));
        assert(irq_set == 2 * (alert || permit));
#else
        if (CONFIG_SHIBA_RAM_SIDE_KEYS) {
            assert(exynos_eint_irq_map(&domain, 1, i) == (permit ? 0 : -EPERM));
            assert(irq_set == 2 * permit);
        } else {
            /* The regular driver path retains its original IRQ policy. */
            assert(!exynos_eint_irq_map(&domain, 1, i) && irq_set == 2);
        }
#endif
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
#if CONFIG_SHIBA_RAM_USB_TCPM
    assert(!shiba_ram_tcpm_bank(&bank) && exynos_eint_irq_map(&domain, 1, 3) == -EPERM);
#endif
    bank.eint_type = EINT_TYPE_WKUP;
    dev.name = "15060000.pinctrl";
    assert(!shiba_ram_key_mask(&bank));
#if HAS_TCPM_IRQ
    assert(!shiba_ram_tcpm_ctrl(&dev) && !shiba_ram_tcpm_bank(&bank));
#endif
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
#if HAS_TCPM_IRQ
    assert(!shiba_ram_tcpm_ctrl(&dev) && !shiba_ram_tcpm_bank(&bank));
#endif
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
    check("gpa8", 3, 0);
    check("gpa8", 5, 0);
#if CONFIG_SHIBA_RAM_TOUCH_IRQ || CONFIG_SHIBA_RAM_USB_TCPM
    unsigned last = CONFIG_SHIBA_RAM_USB_TCPM && CONFIG_SHIBA_RAM_SIDE_KEYS ? 26 : 19;
    for (unsigned fault = 0; fault <= last; ++fault)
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
    profiles = [(*profile, 0) for profile in profiles]
    if tcpm:
        profiles.append((0, 0, 1, 0, 1))
    if combined:
        profiles.append((1, 1, 1, 1, 1))
    for enabled, wake, ufs, irq, alert in profiles:
        flags = [f"-DCONFIG_SHIBA_RAM_SIDE_KEYS={enabled}", f"-DCONFIG_SHIBA_RAM_UFS_TEST={ufs}",
                 f"-DCONFIG_SHIBA_RAM_TOUCH_IRQ={irq}", f"-DHAS_TOUCH_IRQ={int(touch)}",
                 f"-DCONFIG_SHIBA_RAM_USB_TCPM={alert}", f"-DHAS_TCPM_IRQ={int(tcpm)}",
                 f"-DHAS_COMBINED_IRQ={int(combined)}"]
        if wake:
            flags.append("-DCONFIG_SHIBA_RAM_KEY_WAKE=1")
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", *flags,
                        "-x", "c", "-", "-o", test], input=code, text=True, check=True)
        subprocess.run([test], check=True)
print(f"GPIO and IRQ policies passed across {len(fixture_lines)} banks in {len(profiles)} RAM profiles.")
