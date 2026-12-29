"""Run the actual early SPI topology adapter against instrumented OF APIs.

Every construction call is faulted in turn; no partial topology may unlock
the SPI adapter. Arguments: path to the linux-shiba checkout [--require-consumer]
[--require-identity] [--require-irq] [--require-input].
"""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile

raw = (Path(sys.argv[1]) / 'drivers/soc/samsung/shiba-spi-adapter.c').read_text()
source = '\n'.join(line for line in raw.splitlines() if not line.startswith('#include'))
has_consumer = '#ifdef CONFIG_SHIBA_RAM_TOUCH_CONSUMER' in source
has_identity = 'CONFIG_SHIBA_RAM_TOUCH_IDENTITY' in source
has_irq = 'CONFIG_SHIBA_RAM_TOUCH_IRQ' in source
has_input = 'CONFIG_SHIBA_RAM_TOUCH_INPUT' in source
if '--require-consumer' in sys.argv[2:] and not has_consumer:
    raise SystemExit('Missing RAM touch consumer topology')
if '--require-identity' in sys.argv[2:] and not (has_consumer and has_identity):
    raise SystemExit('Missing RAM touch identity topology')
if '--require-irq' in sys.argv[2:] and not (has_consumer and has_identity and has_irq):
    raise SystemExit('Missing RAM touch IRQ topology')
if '--require-input' in sys.argv[2:] and not (has_consumer and has_identity and has_irq and has_input):
    raise SystemExit('Missing RAM touch input topology')

prefix = r"""
#include <assert.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <setjmp.h>
typedef uint32_t u32;
typedef unsigned long resource_size_t;
#define __init
#define __initdata
#define __ro_after_init
#define early_initcall(f)
#define GPIO_ACTIVE_LOW 1
#define IRQ_TYPE_EDGE_FALLING 2
#define U16_MAX UINT16_MAX
#define IS_ENABLED(option) (option)
#define CONFIG_SHIBA_RAM_SPI_HOST consumer
#define CONFIG_SHIBA_TOUCH_PROBE (!consumer && fault != 23)
#define CONFIG_TOUCHSCREEN_GOODIX_BERLIN_SPI berlin_input
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define IORESOURCE_MEM 1
#define MAX_ERRNO 4095
#define IS_ERR_VALUE(x) ((unsigned long)(void *)(x) >= (unsigned long)-MAX_ERRNO)
static inline bool IS_ERR(const void *ptr) { return IS_ERR_VALUE((unsigned long)ptr); }
static inline long PTR_ERR(const void *ptr) { return (long)ptr; }
static inline void *ERR_PTR(long error) { return (void *)error; }
struct property { char name[48]; u32 u[8]; char s[128]; unsigned int count; int type; };
struct device_node { struct device_node *parent; const char *name; u32 phandle; int refs; struct property props[24]; unsigned int count; };
struct of_phandle_args { struct device_node *np; unsigned int args_count; u32 args[8]; };
struct resource { unsigned long start, end, flags; };
struct of_changeset { int unused; };
/* root, old spi, sysreg, gic, usi, child, clock, touch, stock touch, supplies, CS, IRQ bank */
/* Plus GPP21, main PMIC regulators, and the dedicated root consumer. */
static struct device_node n[17];
static unsigned int op_count, fail_op, changes, applied, destroyed;
static bool panicked, berlin_input, consumer, identity, touch_irq;
static int fault;
static jmp_buf panic_env;
static struct { struct device_node *np; struct property prop; bool attach; } pending[40];

static struct property *prop(struct device_node *np, const char *name) {
    if (!np) return NULL;
    for (unsigned int i = 0; i < np->count; i++)
        if (!strcmp(np->props[i].name, name)) return &np->props[i];
    return NULL;
}
static struct property makeprop(const char *name) {
    struct property p = {0};
    assert(strlen(name) < sizeof(p.name));
    strcpy(p.name, name);
    return p;
}
static void setprop(struct device_node *np, struct property p) {
    struct property *old = prop(np, p.name);
    if (old) *old = p;
    else { assert(np->count < 24); np->props[np->count++] = p; }
}
static void seed_s(int id, const char *name, const char *v) {
    struct property p = makeprop(name);
    strcpy(p.s, v); p.count = 1; p.type = 2;
    setprop(n + id, p);
}
static void seed_u(int id, const char *name, u32 v) {
    struct property p = makeprop(name);
    p.u[0] = v; p.count = 1; p.type = 1;
    setprop(n + id, p);
}
static struct device_node *get(struct device_node *np) { if (np) np->refs++; return np; }
static void of_node_put(struct device_node *np) { if (np) { assert(np->refs > 0); np->refs--; } }
static void put_node(struct device_node **np) { of_node_put(*np); }
#define __free(name) __attribute__((cleanup(put_node)))
static struct device_node *of_find_node_by_path(const char *s) {
    if (!strcmp(s, "/")) return get(n);
    if (!strcmp(s, "/spi@111D0000")) return fault == 2 ? NULL : get(n + 1);
    if (!strcmp(s, "/usi@111d00c0")) return fault == 1 ? get(n + 4) : NULL;
    if (!strcmp(s, "/clock-controller@26040000")) return get(n + 6);
    if (!strcmp(s, "/pinctrl@10C40000/gpp21")) return fault == 35 ? NULL : get(n + 14);
    if (!strcmp(s, "/pinctrl@15060000/gpn0")) return fault == 66 ? NULL : get(n + 13);
    if (!strcmp(s, "/acpm_mfd_bus@15500000/s2mpg14mfd@0/regulators"))
        return fault == 36 ? NULL : get(n + 15);
    assert(!"unexpected path");
    return NULL;
}
static bool of_machine_is_compatible(const char *s) { assert(!strcmp(s, "google,ZUMA SHIBA")); return true; }
static int of_property_read_u32(struct device_node *np, const char *name, u32 *v) {
    struct property *p = prop(np, name);
    if (!p || p->type != 1 || !p->count) return -EINVAL;
    *v = p->u[0];
    return 0;
}
static int of_property_read_u32_array(struct device_node *np, const char *name, u32 *v, size_t count) {
    struct property *p = prop(np, name);
    /* Like OF, allow longer arrays unless the caller explicitly checks the length. */
    if (!p || p->type != 1 || p->count < count) return -EINVAL;
    memcpy(v, p->u, count * sizeof(*v));
    return 0;
}
static struct property *of_find_property(struct device_node *np, const char *name, int *len) {
    (void)len;
    return prop(np, name);
}
static __attribute__((unused)) bool of_property_read_bool(struct device_node *np, const char *name) {
    return prop(np, name) != NULL;
}
#define of_property_present of_property_read_bool
static __attribute__((unused)) int of_property_count_u32_elems(struct device_node *np, const char *name) {
    struct property *p = prop(np, name);
    return p && p->type == 1 ? (int)p->count : -EINVAL;
}
static __attribute__((unused)) struct device_node *of_find_node_by_phandle(u32 phandle) {
    return phandle == n[13].phandle ? get(n + 13) : NULL;
}
static bool of_device_is_available(struct device_node *np) {
    struct property *p = prop(np, "status");
    return np && (!p || !strcmp(p->s, "okay"));
}
static bool of_device_is_compatible(struct device_node *np, const char *name) {
    struct property *p = prop(np, "compatible");
    return p && p->type == 2 && !strcmp(p->s, name);
}
static bool of_node_name_eq(struct device_node *np, const char *name) {
    return np && !strcmp(np->name, name);
}
static struct device_node *of_get_compatible_child(struct device_node *np, const char *compatible) {
    assert(np == n + 1);
    if (of_device_is_compatible(n + 8, compatible))
        return get(n + 8);
    return NULL;
}
static __attribute__((unused)) struct device_node *of_get_child_by_name(struct device_node *np,
                                                                       const char *name) {
    if (np == n && !strcmp(name, "shiba-ram-consumer")) return fault == 37 ? get(n + 16) : NULL;
    assert(np == n + 8 && !strcmp(name, "controller-data"));
    return fault == 24 ? NULL : get(n + 11);
}
static struct device_node *of_parse_phandle(struct device_node *np, const char *name, int index) {
    assert(index == 0);
    if (np == n + 1) {
        assert(!strcmp(name, "samsung,usi-phandle"));
        return get(n + 2);
    }
    assert(np == n + 8);
    u32 phandle;
    if (of_property_read_u32(np, name, &phandle))
        return NULL;
    for (int i = 9; i < 11; i++)
        if (n[i].phandle == phandle)
            return get(n + i);
    return NULL;
}
static int of_address_to_resource(struct device_node *np, int i, struct resource *r) {
    assert(i == 0);
    struct property *p = prop(np, "reg");
    if (!p || p->count != 3) return -EINVAL;
    r->start = p->u[1]; r->end = p->u[1] + p->u[2] - 1; r->flags = fault == 5 ? 0x100 : IORESOURCE_MEM;
    return fault == 4 ? -ENODEV : 0;
}
static unsigned long resource_type(struct resource *r) { return r->flags; }
static unsigned long resource_size(struct resource *r) { return r->end - r->start + 1; }
static int of_irq_parse_one(struct device_node *np, int i, struct of_phandle_args *a) {
    assert(np == n + 1 && i == 0);
    if (fault == 6) return -EINVAL;
    a->np = get(n + 3); a->args_count = 4;
    a->args[0] = 0; a->args[1] = fault == 7 ? 407 : 408; a->args[2] = 4; a->args[3] = 0;
    return 0;
}
static void of_changeset_init(struct of_changeset *cs) { (void)cs; assert(!changes); }
static int queue(struct device_node *np, struct property p, bool attach) {
    op_count++;
    if (fail_op == op_count) return -ENOMEM;
    assert(changes < ARRAY_SIZE(pending));
    pending[changes].np = get(np);
    pending[changes].prop = p;
    pending[changes++].attach = attach;
    return 0;
}
static struct device_node *of_changeset_create_node(struct of_changeset *cs, struct device_node *parent, const char *name) {
    (void)cs;
    int i;
    if (parent == n) i = !strcmp(name, "shiba-ram-consumer") ? 16 : 4;
    else if (parent == n + 4) i = 5;
    else if (parent == n + 5) i = 7;
    else {
        assert(parent == n + 7 && !strcmp(name, "controller-data"));
        i = 12;
    }
    assert(!n[i].refs);
    n[i].name = name; n[i].parent = parent;
    get(n + i);
    if (queue(n + i, makeprop(""), true)) { of_node_put(n + i); return NULL; }
    return n + i;
}
static int of_changeset_add_prop_string(struct of_changeset *cs, struct device_node *np, const char *name, const char *s) {
    (void)cs;
    struct property p = makeprop(name);
    p.type = 2; p.count = 1; strcpy(p.s, s);
    return queue(np, p, false);
}
static int of_changeset_update_prop_string(struct of_changeset *cs, struct device_node *np, const char *name, const char *s) {
    assert(prop(np, name));
    return of_changeset_add_prop_string(cs, np, name, s);
}
static int of_changeset_add_prop_u32_array(struct of_changeset *cs, struct device_node *np, const char *name, const u32 *v, size_t count) {
    (void)cs;
    struct property p = makeprop(name);
    assert(count <= 8);
    p.type = 1; p.count = count;
    if (count) memcpy(p.u, v, count * sizeof(u32));
    return queue(np, p, false);
}
static int of_changeset_add_prop_u32(struct of_changeset *cs, struct device_node *np, const char *name, u32 v) {
    return of_changeset_add_prop_u32_array(cs, np, name, &v, 1);
}
static int of_changeset_add_prop_string_array(struct of_changeset *cs, struct device_node *np, const char *name, const char *const *v, size_t count) {
    (void)cs;
    struct property p = makeprop(name);
    p.type = 2; p.count = count;
    char *s = p.s;
    for (size_t i = 0; i < count; i++) { strcpy(s, v[i]); s += strlen(s) + 1; assert(s < p.s + sizeof(p.s)); }
    return queue(np, p, false);
}
static int of_changeset_add_prop_bool(struct of_changeset *cs, struct device_node *np, const char *name) {
    return of_changeset_add_prop_u32_array(cs, np, name, NULL, 0);
}
static int of_changeset_apply(struct of_changeset *cs) {
    (void)cs;
    applied++;
    for (unsigned int i = 0; i < changes; i++)
        if (!pending[i].attach) setprop(pending[i].np, pending[i].prop);
    return fault == 8 ? -EIO : 0;
}
static void of_changeset_destroy(struct of_changeset *cs) {
    (void)cs;
    while (changes) of_node_put(pending[--changes].np);
    destroyed++;
}
static void panic(const char *s, ...) { (void)s; panicked = true; longjmp(panic_env, 1); }
#define pr_info(...) ((void)0)
#define pr_err(...) ((void)0)
"""

suffix = r"""
static void seed(void) {
    memset(n, 0, sizeof(n));
    memset(pending, 0, sizeof(pending));
    changes = applied = destroyed = op_count = 0;
    panicked = false;
    /* __ro_after_init in the driver; the harness starts each case fresh. */
    shiba_spi_ready = false;
    n[0].parent = NULL;
    for (unsigned int i = 1; i < ARRAY_SIZE(n); i++) n[i].parent = n;
    seed_u(0, "#address-cells", 2);
    seed_u(0, "#size-cells", 1);
    seed_s(1, "compatible", "samsung,exynos-spi");
    seed_s(1, "status", "okay");
    seed_u(1, "samsung,usi-offset", 0x101c);
    { struct property p = makeprop("reg"); p.type = 1; p.count = 3; p.u[0] = 0; p.u[1] = 0x111d0000; p.u[2] = 0x1000; setprop(n + 1, p); }
    seed_s(2, "compatible", "syscon");
    n[2].phandle = 0x183;
    n[3].phandle = 0x2e;
    seed_s(3, "compatible", "arm,gic-v3");
    n[3].phandle = 0x01;
    seed_s(6, "compatible", "samsung,zuma-clock");
    seed_u(6, "#clock-cells", 1);
    n[8].parent = n + 1;
    n[9].name = "LDO25M";
    n[9].phandle = 0x621;
    n[10].name = "LDO4M";
    n[10].phandle = 0x6a2;
    seed_s(8, "compatible", "goodix,brl-d");
    seed_u(8, "reg", 0);
    seed_u(8, "vdd-supply", n[9].phandle);
    seed_u(8, "avdd-supply", n[10].phandle);
    if (fault != 55) seed_u(8, "spi-max-frequency", fault == 33 ? 1000000 : 10000000);
    if (fault != 64 && fault != 75) seed_u(8, "goodix,irq-flags", fault == 30 ? 1 : 2);
    if (fault == 74) prop(n + 8, "goodix,irq-flags")->count = 2;
    if (fault != 79) seed_u(8, "goodix,panel-max-x", fault == 31 ? 0 : fault == 81 ? 719 : 1079);
    if (fault != 80) seed_u(8, "goodix,panel-max-y", fault == 32 ? 65536 : fault == 81 ? 1599 : 2399);
    n[13].name = "gpn0";
    n[13].phandle = fault == 29 || fault == 77 ? 0x5c0 : 0x5bf;
    if (fault == 76) n[13].phandle = 0;
    if (fault == 67) seed_s(13, "status", "disabled");
    if (fault != 68) seed_u(13, "interrupt-controller", 0);
    if (fault != 69) seed_u(13, "interrupts", 0);
    if (fault != 78) seed_u(13, "#interrupt-cells", fault == 34 ? 2 : 3);
    n[11].parent = n + 8;
    n[11].name = "controller-data";
    if (fault != 63) seed_u(11, "samsung,spi-chip-select-mode", fault == 25 ? 1 : 0);
    if (fault == 26 || fault == 27 || fault == 28)
        seed_u(11, "cs-clock-delay", fault == 26 ? 5 : 0);
    if (fault == 28) prop(n + 11, "cs-clock-delay")->count = 0;
    struct property gpio = makeprop("goodix,reset-gpio");
    gpio.type = 1; gpio.count = 3; gpio.u[0] = 0x571; gpio.u[1] = 2;
    setprop(n + 8, gpio);
    gpio = makeprop("goodix,irq-gpio");
    gpio.type = 1; gpio.count = 3; gpio.u[0] = 0x5bf;
    if (fault == 70) gpio.count = 4;
    if (fault == 72) gpio.u[1] = 1;
    if (fault == 73) gpio.u[2] = 1;
    if (fault == 76 || fault == 77) gpio.u[0] = n[13].phandle;
    if (fault != 64 && fault != 71) setprop(n + 8, gpio);
    if (fault == 3) prop(n + 1, "samsung,usi-offset")->u[0] = 0x1000;
    if (fault == 9) prop(n + 1, "samsung,usi-offset")->count = 0;
    if (fault == 10) seed_s(1, "status", "disabled");
    if (fault == 11) seed_s(1, "compatible", "samsung,exynos5-hsi2c");
    if (fault == 12) prop(n + 1, "reg")->u[2] = 0xc0;
    if (fault == 13) seed_s(2, "status", "disabled");
    if (fault == 14) seed_s(2, "compatible", "google,zuma-usi");
    if (fault == 15) seed_s(3, "compatible", "arm,gic-v2");
    if (fault == 16) seed_u(0, "#address-cells", 1);
    if (fault == 17) seed_s(8, "compatible", "goodix,unknown");
    if (fault == 18) seed_u(8, "vdd-supply", n[10].phandle);
    if (fault == 19) seed_u(8, "avdd-supply", 0);
    if (fault == 20) prop(n + 8, "goodix,reset-gpio")->u[1] = 1;
    if (fault == 21) prop(n + 8, "goodix,irq-gpio")->count = 2;
    if (fault == 22) seed_s(9, "status", "disabled");
    n[14].name = "gpp21";
    n[14].phandle = 0x571;
    if (fault != 38) seed_u(14, "gpio-controller", 0);
    seed_u(14, "#gpio-cells", fault == 39 ? 3 : 2);
    n[9].parent = n[10].parent = n + 15;
    if (fault == 40) seed_s(14, "status", "disabled");
    if (fault == 41) seed_u(8, "goodix,reset-gpios", 0x571);
    if (fault == 42) prop(n + 8, "goodix,reset-gpio")->count = 4;
    if (fault == 43) prop(n + 8, "goodix,reset-gpio")->u[0] = n[13].phandle;
    if (fault == 44) prop(n + 8, "goodix,reset-gpio")->u[2] = 1;
    if (fault == 45) seed_s(15, "status", "disabled");
    if (fault == 46) prop(n + 8, "vdd-supply")->count = 2;
    if (fault == 47) prop(n + 8, "avdd-supply")->count = 2;
    if (fault == 48) n[9].parent = n;
    if (fault == 49) n[10].parent = n;
    if (fault == 50) seed_s(10, "status", "disabled");
    if (fault == 51) seed_u(8, "vdd-supply", 0);
    if (fault == 52) seed_u(8, "avdd-supply", n[9].phandle);
    if (fault == 53) prop(n + 8, "reg")->count = 2;
    if (fault == 54) n[14].phandle = prop(n + 8, "goodix,reset-gpio")->u[0] = 0;
    if (fault == 56) prop(n + 8, "spi-max-frequency")->count = 2;
    if (fault == 57) seed_u(8, "spi-max-frequency", 6239999);
    if (fault == 58) seed_u(8, "spi-max-frequency", 6240000);
    if (fault == 59) seed_u(8, "spi-max-frequency", 6240001);
    if (fault == 60) seed_s(8, "spi-max-frequency", "6240000");
    if (fault == 61) seed_u(8, "reg", 1);
    if (fault == 62) seed_s(8, "status", "disabled");
    if (fault == 65) prop(n + 11, "samsung,spi-chip-select-mode")->count = 0;
}
static void run(void) {
    seed();
    int ret = -1;
    if (!setjmp(panic_env)) ret = shiba_spi20_adapter_init();
    /* The input profile consumes the same IRQ as the raw tap probe plus panel sizes. */
    bool accepted = fault == 0;
    if (touch_irq)
        accepted |= fault == 27 || (!berlin_input && (fault == 31 || fault == 32)) ||
                    fault == 58 || fault == 59 || fault == 77 || fault == 81;
    else if (identity)
        accepted |= fault == 21 || fault == 27 || (fault >= 29 && fault <= 32) ||
                    fault == 34 || fault == 58 || fault == 59 || fault == 64;
    else if (consumer)
        accepted |= fault == 21 || fault == 24;
    else
        accepted |= berlin_input ? fault == 27 : fault >= 23 && fault <= 28;
    if (accepted && !fail_op) {
        assert(ret == 0 && applied == 1 && shiba_spi20_adapter_ready());
        assert(!of_device_is_available(n + 1));
        assert(n[4].parent == n && n[5].parent == n + 4);
        assert(prop(n + 4, "reg")->u[1] == 0x111d00c0 && prop(n + 4, "reg")->u[2] == 0x20);
        assert(prop(n + 5, "reg")->u[1] == 0x111d0000 && prop(n + 5, "reg")->u[2] == 0xc0);
        assert(prop(n + 4, "samsung,usi2-hsi0") && !prop(n + 5, "samsung,usi2-hsi0"));
        /* exynos-usi looks up pclk/ipclk; spi-s3c64xx looks up spi/spi_busclk0. */
        assert(!strcmp(prop(n + 4, "clock-names")->s, "pclk"));
        assert(!strcmp(prop(n + 4, "clock-names")->s + 5, "ipclk"));
        assert(!strcmp(prop(n + 5, "clock-names")->s, "spi"));
        assert(!strcmp(prop(n + 5, "clock-names")->s + 4, "spi_busclk0"));
        assert(prop(n + 5, "clocks")->count == 4);
        assert(prop(n + 5, "clocks")->u[1] == (identity ? 0x233 : 0x238));
        assert(prop(n + 5, "clocks")->u[3] == (identity ? 0x238 : 0x233));
        /* SPI20 inherits its mux while the touchscreen owns GPP21-2. */
        assert(!prop(n + 5, "pinctrl-names") && !prop(n + 5, "pinctrl-0"));
        if (consumer) {
            struct device_node *node = identity ? n + 7 : n + 16;
            if (identity) {
                assert(!n[16].name && !n[16].count);
                assert(node->parent == n + 5 && !strcmp(node->name, "touch@0"));
                assert(node->count == 6 + touch_irq + 2 * berlin_input && !prop(node, "irq-gpios") &&
                       !prop(node, "interrupts") && !prop(node, "interrupt-parent"));
                if (berlin_input) {
                    assert(of_property_count_u32_elems(node, "touchscreen-size-x") == 1);
                    assert(of_property_count_u32_elems(node, "touchscreen-size-y") == 1);
                    assert(prop(node, "touchscreen-size-x")->u[0] == (fault == 81 ? 720 : 1080));
                    assert(prop(node, "touchscreen-size-y")->u[0] == (fault == 81 ? 1600 : 2400));
                }
                struct property *irq = prop(node, "interrupts-extended");
                if (touch_irq)
                    assert(irq && irq->type == 1 && irq->count == 4 &&
                           irq->u[0] == n[13].phandle && irq->u[1] == 0 &&
                           irq->u[2] == IRQ_TYPE_EDGE_FALLING && irq->u[3] == 0);
                else
                    assert(!irq);
                assert(of_property_count_u32_elems(node, "reg") == 1 && prop(node, "reg")->u[0] == 0);
                assert(of_property_count_u32_elems(node, "spi-max-frequency") == 1 &&
                       prop(node, "spi-max-frequency")->u[0] == 6240000);
                assert(n[12].parent == node && !strcmp(n[12].name, "controller-data"));
                assert(n[12].count == 1 &&
                       of_property_count_u32_elems(n + 12, "samsung,spi-chip-select-mode") == 1 &&
                       prop(n + 12, "samsung,spi-chip-select-mode")->u[0] == 0);
            } else {
                assert(!n[7].name && !n[12].name);
                assert(node->parent == n && !strcmp(node->name, "shiba-ram-consumer"));
                assert(node->count == 4);
            }
            assert(of_device_is_compatible(node, berlin_input ? "goodix,gt9916" : "google,shiba-ram-consumer"));
            struct property *reset = prop(node, "reset-gpios");
            assert(reset && reset->count == 3 && reset->u[0] == n[14].phandle &&
                   reset->u[1] == 2 && reset->u[2] == GPIO_ACTIVE_LOW);
            assert(of_property_count_u32_elems(node, "avdd-supply") == 1);
            assert(of_property_count_u32_elems(node, "vddio-supply") == 1);
            assert(prop(node, "avdd-supply")->u[0] == n[10].phandle);
            assert(prop(node, "vddio-supply")->u[0] == n[9].phandle);
        } else if (berlin_input) {
            assert(n[7].parent == n + 5);
            assert(!strcmp(n[7].name, "touchscreen@0"));
            assert(of_device_is_compatible(n + 7, "goodix,gt9916"));
            assert(!prop(n + 7, "irq-gpios") && !prop(n + 7, "vdd-supply"));
            struct property *irq = prop(n + 7, "interrupts-extended");
            assert(irq && irq->count == 4 &&
                   irq->u[0] == 0x5bf && irq->u[1] == 0 &&
                   irq->u[2] == 2 && irq->u[3] == 0);
            assert(prop(n + 7, "vddio-supply")->u[0] == n[9].phandle);
            assert(prop(n + 7, "avdd-supply")->u[0] == n[10].phandle);
            assert(prop(n + 7, "reset-gpios")->u[0] == 0x571);
            assert(prop(n + 7, "reset-gpios")->u[1] == 2);
            assert(prop(n + 7, "reset-gpios")->u[2] == GPIO_ACTIVE_LOW);
            assert(prop(n + 7, "touchscreen-size-x")->u[0] == 1080);
            assert(prop(n + 7, "touchscreen-size-y")->u[0] == 2400);
            assert(prop(n + 7, "spi-max-frequency")->u[0] == 10000000);
            struct property *cs = prop(n + 12, "samsung,spi-chip-select-mode");
            assert(n[12].parent == n + 7 && cs && cs->u[0] == 0);
        } else if (fault == 23) {
            assert(!prop(n + 7, "compatible"));
        } else {
            assert(n[7].parent == n + 5 && !prop(n + 7, "#gpio-cells"));
            assert(prop(n + 7, "irq-gpios")->u[0] == 0x5bf);
            assert(prop(n + 7, "irq-gpios")->u[1] == 0);
            assert(prop(n + 7, "vdd-supply")->u[0] == n[9].phandle);
            assert(prop(n + 7, "avdd-supply")->u[0] == n[10].phandle);
            assert(prop(n + 7, "reset-gpios")->u[0] == 0x571);
            assert(prop(n + 7, "reset-gpios")->u[1] == 2);
            assert(prop(n + 7, "reset-gpios")->u[2] == GPIO_ACTIVE_LOW);
            struct property *cs = prop(n + 12, "samsung,spi-chip-select-mode");
            if (fault == 0 || fault == 27) {
                assert(n[12].parent == n + 7 && cs && cs->count == 1 && cs->u[0] == 0);
            } else {
                assert(!cs && n[12].parent != n + 7);
            }
        }
    } else {
        /* A panic never returns and the latch is __ro_after_init. */
        assert(panicked == (fault == 8));
        assert(!shiba_spi20_adapter_ready());
        if (panicked) assert(applied == 1);
        else assert(!applied && ret < 0);
    }
    /* panic() never returns in the kernel; the harness stops here too. */
    if (panicked) return;
    if (applied) {
        /* An applied changeset is retained for the boot lifetime. */
        of_changeset_destroy(&shiba_spi_changes);
    }
    for (unsigned int i = 0; i < ARRAY_SIZE(n); i++) assert(n[i].refs == 0);
}
/*
 * A panic never returns and the ready latch is __ro_after_init, so each case
 * runs in its own process. MODE=count prints the construction-call count of
 * the success case; MODE=case runs one fault/fail_op pair and must succeed.
 */
int main(int argc, char **argv) {
    assert(argc == 5);
    fault = atoi(argv[1]);
    fail_op = (unsigned int)atoi(argv[2]);
    bool count = !strcmp(argv[3], "count");
    bool ram_input = !strcmp(argv[4], "ram-input");
    berlin_input = ram_input || !strcmp(argv[4], "input");
    touch_irq = ram_input || !strcmp(argv[4], "irq");
    identity = touch_irq || !strcmp(argv[4], "identity");
    consumer = identity || !strcmp(argv[4], "consumer");
    run();
    if (count) printf("%u\n", op_count);
    return 0;
}
"""

with tempfile.TemporaryDirectory(prefix='shiba-spi-topology-') as tmp:
    c = Path(tmp) / 'test.c'
    exe = Path(tmp) / 'test'
    c.write_text(prefix + '\n' + source + '\n' + suffix)

    def case(fault, fail_op, profile):
        subprocess.run([str(exe), str(fault), str(fail_op), 'case', profile], check=True)

    for profile, faults in (
        ('probe', range(1, 29)),
        ('input', (*range(1, 23), *range(24, 35))),
        ('consumer', (*range(1, 23), 24, *range(35, 55))),
        ('identity', (*range(1, 23), *range(24, 66))),
        ('irq', (*range(1, 23), *range(24, 79))),
        ('ram-input', (*range(1, 23), *range(24, 82))),
    ):
        if profile == 'consumer' and not has_consumer:
            continue  # Older installed kernel pins lack the RAM-only consumer.
        if profile == 'identity' and not has_identity:
            continue
        if profile == 'irq' and not has_irq:
            continue
        if profile == 'ram-input' and not has_input:
            continue
        flags = []
        if profile in ('consumer', 'identity', 'irq', 'ram-input'):
            flags.append('-DCONFIG_SHIBA_RAM_TOUCH_CONSUMER=1')
        if profile in ('identity', 'irq', 'ram-input'):
            flags.append('-DCONFIG_SHIBA_RAM_TOUCH_IDENTITY=1')
        if profile in ('irq', 'ram-input'):
            flags.append('-DCONFIG_SHIBA_RAM_TOUCH_IRQ=1')
        if profile == 'ram-input':
            flags.append('-DCONFIG_SHIBA_RAM_TOUCH_INPUT=1')
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-misleading-indentation', '-Wno-sign-compare',
                        *flags, str(c), '-o', str(exe)], check=True)
        count = int(subprocess.check_output([str(exe), '0', '0', 'count', profile]))
        for fault in faults:
            case(fault, 0, profile)
        for fail_op in range(1, count + 1):
            case(0, fail_op, profile)
        print(f'{profile}: {len(faults) + 1} SPI topology cases + {count} construction failures passed')
print('spi topology sha256:', hashlib.sha256(raw.encode()).hexdigest())
