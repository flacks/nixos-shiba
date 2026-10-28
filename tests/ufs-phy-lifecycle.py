"""Actual host/PHY functions against generic-PHY counter and clock boundaries."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
phy = (root / 'drivers/phy/samsung/phy-samsung-ufs.c').read_text()
host = (root / 'drivers/ufs/host/ufs-exynos.c').read_text()

def function(source, name):
    match = re.search(r'static int ' + name + r'\(.*?\n\}', source, re.S)
    assert match, name
    return match.group()

prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <errno.h>
enum { CFG_PRE_INIT, CFG_POST_INIT };
struct clk_bulk_data { int unused; };
struct samsung_ufs_phy_drvdata { int num_clks; };
struct samsung_ufs_phy {
    void *dev; const struct samsung_ufs_phy_drvdata *drvdata;
    struct clk_bulk_data *clks; int ufs_phy_state; bool clocks_enabled; unsigned lane_cnt;
};
struct phy { int init_count, power_count; struct samsung_ufs_phy *data; struct { unsigned bus_width; } attrs; };
struct ufs_hba { void *dev; };
struct exynos_ufs { struct ufs_hba *hba; struct phy *phy; unsigned avail_ln_rx, avail_ln_tx; };
static unsigned enables, disables, calibrations, on_callbacks, off_callbacks;
static int clock_count;
static bool fail_isolate, fail_deisolate, fail_clock, fail_cal;
#define dev_err(...) ((void)0)
#define WARN(...) ((void)0)
#define PA_AVAILRXDATALANES 1
#define PA_AVAILTXDATALANES 2
#define UIC_ARG_MIB(x) (x)
static int ufshcd_dme_get(struct ufs_hba *h, int a, unsigned *v) { *v=2; return 0; }
static void phy_set_bus_width(struct phy *p, unsigned width) { assert(width==2); p->attrs.bus_width=width; }
static struct samsung_ufs_phy *get_samsung_ufs_phy(struct phy *p) { return p->data; }
static int samsung_ufs_phy_ctrl_isol(struct samsung_ufs_phy *p, unsigned isol) {
    return (isol ? fail_isolate : fail_deisolate) ? -EIO : 0;
}
static int clk_bulk_prepare_enable(int n, struct clk_bulk_data *c) {
    if (fail_clock) return -EIO;
    assert(clock_count==0); enables++;clock_count++;return 0;
}
static void clk_bulk_disable_unprepare(int n, struct clk_bulk_data *c) {
    assert(clock_count==1);disables++;clock_count--;
}
static int samsung_ufs_phy_calibrate(struct phy *p) {
    calibrations++;p->data->ufs_phy_state=CFG_POST_INIT;return fail_cal?-EIO:0;
}
'''
generic = r'''
/* Mirror drivers/phy/phy-core.c's callback/counter order, including failure. */
static int phy_init(struct phy *p) {
    int ret=0;if(!p->init_count)ret=samsung_ufs_phy_init(p);
    if(!ret)p->init_count++;return ret;
}
static int phy_exit(struct phy *p) { assert(p->init_count>0);p->init_count--;return 0; }
static int phy_power_on(struct phy *p) {
    int ret=0;if(!p->power_count){on_callbacks++;ret=samsung_ufs_phy_power_on(p);}
    if(!ret)p->power_count++;return ret;
}
static int phy_power_off(struct phy *p) {
    assert(p->power_count>0);int ret=0;
    if(p->power_count==1){off_callbacks++;ret=samsung_ufs_phy_power_off(p);}
    if(!ret)p->power_count--;return ret;
}
'''
suffix = r'''
int main(void) {
    const struct samsung_ufs_phy_drvdata data={1};
    struct samsung_ufs_phy state={.drvdata=&data};
    struct phy phy={.data=&state};struct ufs_hba hba={0};
    struct exynos_ufs ufs={.hba=&hba,.phy=&phy,.avail_ln_rx=2,.avail_ln_tx=2};
    assert(!exynos_ufs_phy_init(&ufs));
    assert(phy.power_count==1&&phy.init_count==1&&clock_count==1&&on_callbacks==1);
    fail_isolate=true;assert(exynos_ufs_phy_init(&ufs)==-EIO);
    assert(phy.power_count==1&&phy.init_count==1&&clock_count==0&&!state.clocks_enabled);
    assert(disables==1&&on_callbacks==1);
    /* Repeat failure must not disable an already disabled bulk clock. */
    assert(exynos_ufs_phy_init(&ufs)==-EIO);assert(disables==1&&on_callbacks==1);
    fail_isolate=false;assert(!exynos_ufs_phy_init(&ufs));
    assert(phy.power_count==1&&phy.init_count==1&&clock_count==1&&state.clocks_enabled);
    assert(enables==2&&disables==1&&on_callbacks==2&&calibrations==2);
    assert(!phy_power_off(&phy));assert(!phy_exit(&phy));
    fail_cal=true;assert(exynos_ufs_phy_init(&ufs)==-EIO);
    assert(!clock_count&&!phy.power_count&&!phy.init_count&&!state.clocks_enabled);
    fail_cal=false;assert(!exynos_ufs_phy_init(&ufs));
    assert(clock_count==1&&phy.power_count==1&&phy.init_count==1&&calibrations==4);
    assert(!phy_power_off(&phy));assert(!phy_exit(&phy));
    fail_deisolate=true;unsigned old=enables;assert(exynos_ufs_phy_init(&ufs)==-EIO);
    assert(enables==old&&!clock_count&&!phy.power_count&&!phy.init_count);
    fail_deisolate=false;fail_clock=true;assert(exynos_ufs_phy_init(&ufs)==-EIO);
    assert(!clock_count&&!phy.power_count&&!phy.init_count);
    puts("PHY lifecycle: failed isolation, repeated failure, host retry, calibration, de-isolation and clock failure pass; generic-PHY counters modeled");
}
'''
source = prefix + '\n'.join(function(phy, n) for n in (
    'samsung_ufs_phy_init', 'samsung_ufs_phy_power_on', 'samsung_ufs_phy_power_off'))
source += generic + function(host, 'exynos_ufs_phy_init') + suffix
with tempfile.TemporaryDirectory(prefix='shiba-ufs-phy-') as tmp:
    p = Path(tmp)
    (p / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                    '-Wno-unused-variable', '-Wno-misleading-indentation', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(p / 'test.c'), '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
