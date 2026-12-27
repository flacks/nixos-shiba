"""Actual OF create/population paths with modeled notification timing.

The late control reproduces stage69: a dynamically created parent gets
OF_POPULATED but not OF_POPULATED_BUS, and its children are then skipped.
This checks device creation, not UFS hardware or the rest of OF reconfiguration.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
platform = (root / 'drivers/of/platform.c').read_text()
ufs = (root / 'drivers/soc/samsung/shiba-ufs-handoff.c').read_text()
usb = (root / 'drivers/soc/samsung/shiba-usb-handoff.c').read_text()
makefile = (root / 'drivers/soc/samsung/Makefile').read_text()
main = (root / 'init/main.c').read_text()
assert main.index('driver_init();') < main.index('do_initcalls();')
assert 'early_initcall(shiba_usb_handoff_init);' in usb
before, profiles = makefile.split("ifdef CONFIG_SHIBA_RAM_UFS_TEST")
ram, ordinary = profiles.split("else", 1)
usb_object = "obj-$(CONFIG_SHIBA_USB_HANDOFF)"
wdt_object = "obj-$(CONFIG_SHIBA_WDT_CORE_HANDOFF)"
ufs_object = "obj-$(CONFIG_SHIBA_UFS_HANDOFF)"
assert usb_object in before
assert ram.index(wdt_object) < ram.index(ufs_object)
assert ordinary.index(ufs_object) < ordinary.index(wdt_object)
early = 'early_initcall(shiba_ufs_handoff_init);' in ufs


def function(name):
    # Capture the actual complete function, without cloning its decisions.
    match = re.search(r'(?:static )?(?:struct platform_device \*|int )\s*' + name + r'\(.*?\n\}', platform, re.S)
    assert match, name
    return match.group()


prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
enum { OF_POPULATED, OF_POPULATED_BUS };
struct device_node { unsigned flags; bool bus; struct device_node *child, *sibling, *parent; };
struct device { uint64_t coherent_dma_mask, *dma_mask; void *bus, *platform_data; struct device_node *of_node; };
struct platform_device { struct device dev; };
struct of_device_id { int unused; };
struct of_dev_auxdata { const char *name; void *platform_data; };
static struct platform_device devices[16];
static unsigned count;
static int platform_bus_type;
static const struct of_device_id normal[1], of_skipped_node_table[1];
#define DMA_BIT_MASK(n) ((1ULL << (n))-1)
#define pr_debug(...) ((void)0)
#define unlikely(x) (x)
#define for_each_child_of_node_scoped(np, child) for (struct device_node *child=(np)->child; child; child=child->sibling)
static bool of_device_is_available(struct device_node *n) { return true; }
static bool of_node_test_and_set_flag(struct device_node *n, unsigned f) { bool old=n->flags&(1U<<f); n->flags|=1U<<f; return old; }
static bool of_node_check_flag(struct device_node *n, unsigned f) { return n->flags&(1U<<f); }
static void of_node_set_flag(struct device_node *n, unsigned f) { n->flags|=1U<<f; }
static void of_node_clear_flag(struct device_node *n, unsigned f) { n->flags&=~(1U<<f); }
static struct platform_device *of_device_alloc(struct device_node *n, const char *id, struct device *p) { assert(count<16); struct platform_device *d=&devices[count++];d->dev.of_node=n;return d; }
static void of_msi_configure(struct device *d, struct device_node *n) { }
static int of_device_add(struct platform_device *d) { return 0; }
static void platform_device_put(struct platform_device *d) { }
static bool of_property_present(struct device_node *n, const char *p) { return true; }
static bool of_device_is_compatible(struct device_node *n, const char *p) { return false; }
static const struct of_dev_auxdata *of_dev_lookup(const struct of_dev_auxdata *l, struct device_node *n) { return NULL; }
static const struct of_device_id *of_match_node(const struct of_device_id *m, struct device_node *n) { return m!=of_skipped_node_table && n->bus ? normal : NULL; }
static void of_amba_device_create(struct device_node *n, const char *id, void *data, struct device *p) { assert(false); }
'''

suffix = r'''
static unsigned scenario(bool notifier_registered) {
    struct device_node parent={.bus=true}, child[5]={0};
    memset(devices,0,sizeof(devices));count=0;
    parent.child=&child[0];
    for(unsigned i=0;i<5;i++) { child[i].parent=&parent; if(i<4)child[i].sibling=&child[i+1]; }
    /* Model OF_RECONFIG_CHANGE_ADD's root and OF_POPULATED_BUS gates.
     * All changeset properties are already applied before notifications. */
    if(notifier_registered) {
        assert(of_platform_device_create_pdata(&parent,NULL,NULL,NULL));
        for(unsigned i=0;i<5;i++)
            if(of_node_check_flag(&parent,OF_POPULATED_BUS))
                assert(of_platform_device_create_pdata(&child[i],NULL,NULL,NULL));
    }
    assert(!of_platform_bus_create(&parent,normal,NULL,NULL,true));
    unsigned children=0;
    for(unsigned i=0;i<5;i++) children+=of_node_check_flag(&child[i],OF_POPULATED);
    assert(count==children+1);
    unsigned before=count;
    assert(!of_platform_bus_create(&parent,normal,NULL,NULL,true));
    assert(count==before);
    return children;
}
int main(void) {
    assert(scenario(true)==0); /* stage69 late attach control */
    assert(scenario(false)==5); /* early attach control */
    printf("late attach: 0 children; early attach: 5 children; actual registration: %s\n", ACTUAL_EARLY?"early":"late");
    if(scenario(!ACTUAL_EARLY)!=5) {
        fputs("UFS topology created after notifier registration: children never populated\n",stderr);
        return 1;
    }
    return 0;
}
'''

with tempfile.TemporaryDirectory(prefix='shiba-ufs-population-') as tmp:
    c = Path(tmp) / 'actual.c'
    c.write_text(prefix + function('of_platform_device_create_pdata') + '\n' +
                 function('of_platform_bus_create') + '\n' + suffix)
    exe = Path(tmp) / 'actual'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    '-DACTUAL_EARLY=' + str(int(early)), str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
