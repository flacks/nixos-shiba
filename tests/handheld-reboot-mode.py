# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the actual early DT translation with synthetic OF inputs."""
from pathlib import Path
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / "drivers/soc/samsung/shiba-usb-handoff.c").read_text()
start = source.index("static int __init shiba_bootloader_mode(")
function = source[start:source.index("\n}", start) + 2]
assert "IS_ENABLED(CONFIG_SHIBA_BOOTLOADER_REBOOT)" in source
assert source.index("ret = shiba_bootloader_mode(pmu)") < source.index("ret = of_changeset_apply(")

model = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#define __init
#define __free(t)
#define OF_POPULATED 1
#define U32_MAX UINT32_MAX
typedef uint32_t u32;
struct device_node { u32 phandle; };
struct of_changeset { int count; };
static struct device_node stock_node, pmu_node = {42}, new_node;
static struct of_changeset shiba_usb_changes;
static int fault;

static struct device_node *of_find_node_by_path(const char *path) {
    assert(!strcmp(path, "/pixel-reboot"));
    return fault == 1 ? NULL : &stock_node;
}
static int of_device_is_available(struct device_node *np) {
    return np == &stock_node && fault != 2;
}
static int of_device_is_compatible(struct device_node *np, const char *compat) {
    return np == &stock_node && !strcmp(compat, "google,pixel-reboot") && fault != 3;
}
static int of_node_check_flag(struct device_node *np, int flag) {
    assert(np == &stock_node && flag == OF_POPULATED);
    return fault == 4;
}
static int of_property_count_u32_elems(struct device_node *np, const char *key) {
    assert(np == &stock_node);
    return fault == (!strcmp(key, "syscon") ? 5 : 6) ? 2 : 1;
}
static int of_property_read_u32(struct device_node *np, const char *key, u32 *v) {
    assert(np == &stock_node);
    if (!strcmp(key, "syscon")) {
        *v = fault == 7 ? 43 : 42;
        return fault == 8;
    }
    assert(!strcmp(key, "reboot-cmd-offset"));
    *v = fault == 9 ? 0x814 : 0x810;
    return fault == 10;
}
static struct device_node *of_find_compatible_node(void *from, void *type, const char *key) {
    assert(!from && !type && !strcmp(key, "syscon-reboot-mode"));
    return fault == 11 ? &new_node : NULL;
}
static int of_get_child_count(struct device_node *pmu) {
    assert(pmu == &pmu_node);
    return fault == 12;
}
static int step(struct of_changeset *cs, int n) {
    assert(cs == &shiba_usb_changes && ++cs->count == n);
    return fault == n + 12 ? -ENOMEM : 0;
}
static int shiba_usb_disable(struct device_node *np) {
    assert(np == &stock_node);
    return step(&shiba_usb_changes, 1);
}
static struct device_node *of_changeset_create_node(struct of_changeset *cs,
        struct device_node *parent, const char *name) {
    assert(parent == &pmu_node && !strcmp(name, "/system-controller@15460000/reboot-mode"));
    return step(cs, 2) ? NULL : &new_node;
}
static int of_changeset_add_prop_string(struct of_changeset *cs, struct device_node *np,
        const char *key, const char *value) {
    assert(np == &new_node && !strcmp(key, "compatible") && !strcmp(value, "syscon-reboot-mode"));
    return step(cs, 3);
}
static int of_changeset_add_prop_u32(struct of_changeset *cs, struct device_node *np,
        const char *key, u32 value) {
    assert(np == &new_node);
    if (!strcmp(key, "offset") && value == 0x810) return step(cs, 4);
    if (!strcmp(key, "mask") && value == U32_MAX) return step(cs, 5);
    assert(!strcmp(key, "mode-bootloader") && value == 0xfc);
    return step(cs, 6);
}
"""
main = r"""
int main(void) {
    assert(!shiba_bootloader_mode(&pmu_node) && shiba_usb_changes.count == 6);
    for (fault = 1; fault <= 18; fault++) {
        shiba_usb_changes.count = 0;
        assert(shiba_bootloader_mode(&pmu_node) < 0);
        assert(shiba_usb_changes.count == (fault > 12 ? fault - 12 : 0));
    }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "test"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-x", "c", "-", "-o", exe],
                   input=model + function + main, text=True, check=True)
    subprocess.run([exe], check=True)
print("Bootloader mode passed the stock DT case, 12 invalid inputs and six changeset errors.")
