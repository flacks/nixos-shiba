"""Run the actual early SPI topology adapter against instrumented OF APIs.

Every construction call is faulted in turn; no partial topology may unlock
the SPI adapter. Argument: path to the linux-shiba checkout.
"""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile

raw = (Path(sys.argv[1]) / 'drivers/soc/samsung/shiba-spi-adapter.c').read_text()
source = '\n'.join(line for line in raw.splitlines() if not line.startswith('#include'))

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
/* root, old spi, sysreg, gic, usi, child, clock */
static struct device_node n[7];
static unsigned int op_count, fail_op, changes, applied, destroyed;
static bool panicked;
static int fault;
static jmp_buf panic_env;
static struct { struct device_node *np; struct property prop; bool attach; } pending[32];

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
static struct device_node *of_find_node_by_path(const char *s) {
    if (!strcmp(s, "/")) return get(n);
    if (!strcmp(s, "/spi@111D0000")) return fault == 2 ? NULL : get(n + 1);
    if (!strcmp(s, "/usi@111d00c0")) return fault == 1 ? get(n + 4) : NULL;
    if (!strcmp(s, "/clock-controller@26040000")) return get(n + 6);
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
static struct property *of_find_property(struct device_node *np, const char *name, int *len) {
    (void)len;
    return prop(np, name);
}
static bool of_device_is_available(struct device_node *np) {
    struct property *p = prop(np, "status");
    return np && (!p || !strcmp(p->s, "okay"));
}
static bool of_device_is_compatible(struct device_node *np, const char *name) {
    struct property *p = prop(np, "compatible");
    return p && p->type == 2 && !strcmp(p->s, name);
}
static struct device_node *of_parse_phandle(struct device_node *np, const char *name, int index) {
    assert(np == n + 1 && index == 0);
    assert(!strcmp(name, "samsung,usi-phandle"));
    return get(n + 2);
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
    assert(changes < 32);
    pending[changes].np = get(np);
    pending[changes].prop = p;
    pending[changes++].attach = attach;
    return 0;
}
static struct device_node *of_changeset_create_node(struct of_changeset *cs, struct device_node *parent, const char *name) {
    (void)cs;
    int i = parent == n ? 4 : 5;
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
    for (int i = 1; i < 7; i++) n[i].parent = n;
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
    if (fault == 3) prop(n + 1, "samsung,usi-offset")->u[0] = 0x1000;
    if (fault == 9) prop(n + 1, "samsung,usi-offset")->count = 0;
    if (fault == 10) seed_s(1, "status", "disabled");
    if (fault == 11) seed_s(1, "compatible", "samsung,exynos5-hsi2c");
    if (fault == 12) prop(n + 1, "reg")->u[2] = 0xc0;
    if (fault == 13) seed_s(2, "status", "disabled");
    if (fault == 14) seed_s(2, "compatible", "google,zuma-usi");
    if (fault == 15) seed_s(3, "compatible", "arm,gic-v2");
    if (fault == 16) seed_u(0, "#address-cells", 1);
}
static void run(void) {
    seed();
    int ret = -1;
    if (!setjmp(panic_env)) ret = shiba_spi20_adapter_init();
    if (fault == 0 && !fail_op) {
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
    } else {
        /* A panic never returns and the latch is __ro_after_init. */
        if (!panicked) assert(!shiba_spi20_adapter_ready());
        if (fault == 8) assert(panicked && applied == 1);
        else if (!panicked) assert(!applied && ret < 0);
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
    assert(argc == 4);
    fault = atoi(argv[1]);
    fail_op = (unsigned int)atoi(argv[2]);
    bool count = !strcmp(argv[3], "count");
    run();
    if (count) printf("%u\n", op_count);
    return 0;
}
"""

with tempfile.TemporaryDirectory(prefix='shiba-spi-topology-') as tmp:
    c = Path(tmp) / 'test.c'
    exe = Path(tmp) / 'test'
    c.write_text(prefix + '\n' + source + '\n' + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-misleading-indentation', '-Wno-sign-compare',
                    str(c), '-o', str(exe)], check=True)
    def case(fault, fail_op, mode='case'):
        subprocess.run([str(exe), str(fault), str(fail_op), mode], check=True)

    count = int(subprocess.check_output([str(exe), '0', '0', 'count']))
    for fault in range(1, 17):
        case(fault, 0)
    for fail_op in range(1, count + 1):
        case(0, fail_op)
print(f'17 actual-C SPI topology cases + {count} construction failures passed')
print('spi topology sha256:', hashlib.sha256(raw.encode()).hexdigest())
