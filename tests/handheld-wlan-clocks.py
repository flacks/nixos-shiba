# SPDX-License-Identifier: GPL-2.0-only
"""Run the development WLAN clock, ELBI and PERST checks against fake PM, MMIO and GPIOs."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
source = (kernel / "drivers/soc/samsung/shiba-wlan-pcie-snapshot.c").read_text()
body = source[source.index("#define SHIBA_CMU_HSI2"):source.index("static struct device *shiba_wlan_device")]
header = (kernel / "include/linux/soc/samsung/shiba.h").read_text()
top = header[header.index("struct shiba_wlan_top {"):header.index("int shiba_wlan_top_sample")]
clock = (kernel / "drivers/clk/samsung/clk-shiba-peric1.c").read_text()
helper = clock.split("int shiba_wlan_top_sample(", 1)[1].split("\n}", 1)[0]
assert re.findall(r"readl\(cmu->top \+ (0x[0-9a-f]+)\)", helper) == [
    "0x10b0", "0x18a8", "0x20d8", "0x10b4", "0x18ac", "0x20dc"]
assert 'debugfs_create_file("shiba-wlan-clocks", 0400,' in source
assert 'debugfs_create_file("shiba-wlan-elbi", 0400,' in source
assert 'debugfs_create_file("shiba-wlan-setup", 0400,' in source
assert 'debugfs_create_file("shiba-wlan-perst", 0200,' in source
pll = source[source.index("static int shiba_pll_stop"):source.index("static int shiba_phy_restore")]
restore = source.index("static int shiba_eq_restore")
cycle = source.index("static int shiba_eq_cycle", restore)
observe = source.index("static int shiba_phy_observe", cycle)
mnak_restore = source.index("static int shiba_mnak_restore", restore)
qch_restore = source.index("static int shiba_qch_restore", mnak_restore)
pending_restore = source.index("static int shiba_pending_restore", qch_restore)
selector_restore = source.index("static int shiba_linkdown_restore", pending_restore)
mode_restore = source.index("static int shiba_mode_restore", selector_restore)
selector_set = source.index("static int shiba_linkdown_select", mode_restore)
pending_set = source.index("static int shiba_pending_request", selector_set)
qch_set = source.index("static int shiba_qch_select", pending_set)
mnak_set = source.index("static int shiba_mnak_select", qch_set)
mode_set = source.index("static int shiba_release_cycle", mnak_set)
for fn, value, reg in ((source[mnak_restore:qch_restore], "0", "MSTR_PEND_SEL_NAK"),
                       (source[qch_restore:pending_restore], "SHIBA_QCH_IDLE", "QCH_SEL"),
                       (source[pending_restore:selector_restore], "0", "APP_XFER_PENDING"),
                       (source[selector_restore:mode_restore], "0", "LINKDOWN_RST_CTRL_SEL"),
                       (source[mode_restore:selector_set], "0", "EXIT_MODE"),
                       (source[selector_set:pending_set], "SHIBA_LINKDOWN_MANUAL", "LINKDOWN_RST_CTRL_SEL"),
                       (source[pending_set:qch_set], "1", "APP_XFER_PENDING"),
                       (source[qch_set:mnak_set], "0", "QCH_SEL"),
                       (source[mnak_set:mode_set], "1", "MSTR_PEND_SEL_NAK"),
                       (source[mode_set:cycle], "SHIBA_MODE_TARGET", "EXIT_MODE")):
    assert [line.strip() for line in fn.splitlines() if "writel" in line] == [
        f"writel({value}, regs->elbi + SHIBA_{reg});"]
train = source.index("static int shiba_train_once", restore)
assert [line.strip() for line in source[train:mnak_restore].splitlines() if "writel" in line] == [
    "writel(1, regs->elbi + SHIBA_APP_LTSSM_ENABLE);", "writel(0, regs->elbi + SHIBA_APP_LTSSM_ENABLE);"]
cfg = source.index("static int shiba_cfg_restore", restore)
assert [line.strip() for line in source[cfg:train].splitlines() if "writel" in line] == [
    "writel(shiba_cfg_idle[i], addr);", "writel(0, regs->bridge + PCI_PRIMARY_BUS);",
    "writel(page, addr);", "writel(t->selector[0], addr);",
    "writel(PCI_ROM_ADDRESS_MASK, addr);", "writel(t->rom[0], addr);",
    "writel(~0U, addr);", "writel(saved, addr);",
    "writel(shiba_bar_targets[count], addr);", "writel(t->header[4 + i], addr);",
    "writel(SHIBA_CFG_BUSES, regs->bridge + PCI_PRIMARY_BUS);", "writel(shiba_cfg_live[i], addr);"]
assert source.count("readl(regs->bar0)") == 2
assert source.count("readl(regs->bar0 + SHIBA_EROM_PTR)") == 1
assert source.count("readl(regs->bar0 + offset)") == 1
assert "u32 coreinfo[SHIBA_EROM1_ENTRIES][2];" in source
assert "u32 offset = base + i * sizeof(u32);" in source
assert "regs->oobr_cores_test ? SHIBA_OOBR_OFFSET(entry)" in source
assert "entry * sizeof(*regs->coreinfo)" in source
assert "size = SHIBA_OOBR_LAST + sizeof(u32);" in source
assert "size = SHIBA_EROM2_END;" in source
assert "size = SHIBA_EROM2_CORES_END;" in source
assert "u32 offset = shiba_erom2_start(regs) + i * sizeof(u32);" in source
assert "sizeof(regs->coreinfo) != SHIBA_NCI_EROM2 - SHIBA_NCI_EROM1" in source
assert "regs->chipid_test || regs->bar0))" in source
owned = source[source.index("static int shiba_match_bars("):source.index("/* BCM4398 uses")]
assert [line.strip() for line in owned.splitlines() if re.search(r"regs->bar0\b", line)] == [
    "regs->chipid_test || regs->bar0))",
    "regs->bar0 = ioremap(pci_resource_start(dev, 0), sizeof(u32));",
    "if (!regs->bar0)", "iounmap(regs->bar0);", "regs->bar0 = NULL;"]
assert len(re.findall(r"regs->bar0\b", source.replace(owned, ""))) == 5
assert "regs->bar0 + regs->erom2" not in source
clock = source[source.index("static int shiba_ccc_sample("):source.index("#define SHIBA_BAR0_WIN")]
retrain = clock[clock.index("static int shiba_retrain("):clock.index("static int shiba_cfg_common_clock(")]
assert "regs->cfg" not in retrain and "writel(" not in clock
assert retrain.count("writew(") == 1 and "shiba_train_once(" not in retrain
assert "if (!ret && regs->retrain_test) {" in clock
clock = clock.replace(retrain, "")
assert "PCI_EXP_LNKCTL_RL" not in clock
assert "void __iomem *root = regs->bridge + SHIBA_EXP_CAP + PCI_EXP_LNKCTL;" in clock
assert "void __iomem *ep = regs->cfg + SHIBA_EP_LINK;" in clock
assert clock.count("writew(") == 5
assert [line.strip() for line in clock.splitlines() if "readl(" in line] == [
    "word = readl(regs->cfg + PCI_COMMAND);", "word = readl(regs->cfg + SHIBA_EP_LINK);"]
assert source.replace(retrain, "").replace(clock, "").count("readl(regs->cfg") == 1
assert "*word = readl(regs->cfg + offset);" in source[cfg:train]
ext_walk = source[source.index("static int shiba_cfg_extcaps("):source.index("/* The fixed capability chain places")]
ctl_walk = source[source.index("static int shiba_cfg_lane("):source.index("static int shiba_cfg_extcaps(")]
pme = ctl_walk[ctl_walk.index("static int shiba_cfg_pme("):ctl_walk.index("/* Read the root port on the same link")]
assert pme.count("writew(") == 1 and "writel(" not in pme
assert "static const u16 target[] = { 0x4008, 0x4108 };" in pme
assert "#define SHIBA_EP_PM_CAP\t0x48" in ctl_walk
assert source.count("shiba_cfg_pme(regs)") == 1
assert "if (!ret && regs->pme_test)\n\t\tret = shiba_cfg_pme(regs);" in source[cfg:train]
ctl_walk = ctl_walk.replace(pme, "")
ep_intx = source[source.index("static int shiba_cfg_intx_sample("):source.index("static int shiba_ccc_sample(")]
assert ep_intx.count("writew(") == 1 and "writel(" not in ep_intx
assert "static const u16 mask[] = { PCI_COMMAND_INTX_DISABLE, 0 };" in ep_intx
assert "shiba_cfg_word(regs, PCI_COMMAND, &word)" in ep_intx
assert source.replace(ep_intx, "").replace(pme, "").replace(ext_walk, "").replace(ctl_walk, "").count("shiba_cfg_word(regs,") == 12
assert [line.strip() for line in ctl_walk.splitlines() if "shiba_cfg_word(" in line] == [
    "ret = shiba_cfg_word(regs, PCI_COMMAND, &word);",
    "ret = shiba_cfg_word(regs, pos + caps[i], &word);",
    "ret = shiba_cfg_word(regs, pos + controls[i], &word);"]
assert [line.strip() for line in source.splitlines() if "readw(" in line or "readb(" in line] == [
    "first = readw(addr);", "second = readw(addr);",
    "return readw(exp + PCI_EXP_RTCAP) == PCI_EXP_RTCAP_RRS_SV &&",
    "readw(exp + PCI_EXP_RTCTL) == ctl &&",
    "if (readl(pm) != 0xc9c35001 || readw(pm + PCI_PM_PMC) != 0xc9c3 ||",
    "readw(pm + PCI_PM_CTRL) != PCI_PM_CTRL_NO_SOFT_RESET)",
    "readw(regs->bridge + PCI_BRIDGE_CONTROL) == PCI_BRIDGE_CTL_SERR;",
    "serr[0] = readw(addr);", "serr[1] = readw(addr);", "second = readw(addr);",
    "serr[2] = readw(addr);", "if (!readw(addr) && !shiba_size_check(regs, header))",
    "return readw(regs->bridge + PCI_STATUS) == PCI_STATUS_CAP_LIST &&",
    "readw(regs->bridge + PCI_COMMAND) == command &&",
    "value = readb(regs->cfg + offset);", "value = readw(regs->cfg + offset);"]
assert "write" not in re.sub(r"/\*.*?\*/", "", ctl_walk, flags=re.S)
rcb = source[source.index("static int shiba_rcb_check("):source.index("static int shiba_cfg_intx_sample(")]
assert rcb.count("shiba_cfg_word(") == 1 and "shiba_cfg_word(regs, SHIBA_EP_LINK, &t->rcb_link[1])" in rcb
assert "#define SHIBA_EP_LINK\t(0xac + PCI_EXP_LNKCTL)" in source
assert rcb.count("writew(") == 1 and "writel(" not in rcb
assert "pci->class_view = false;" in ctl_walk and "0x8bc" not in ctl_walk
assert "DECLARE_PCI_FIXUP" not in source
pci_ops = source[source.index("struct shiba_pci_probe {"):source.index("static int shiba_cfg_readback(")]
assert "pci_generic_config_read(bus, devfn, where, size, value)" in pci_ops
assert "return PCIBIOS_SET_FAILED;" in pci_ops and ".write = shiba_pci_no_write," in pci_ops
assert not any(op in pci_ops for op in ("shiba_cfg_check(", "pci_bus_write", "pci_host_probe(", "pci_scan_"))
l1ss_walk = ext_walk[ext_walk.index("static int shiba_root_ext_word("):]
ext_walk = ext_walk.replace(l1ss_walk, "")
assert "write" not in l1ss_walk and "pci_bus" not in l1ss_walk
assert l1ss_walk.count("readl(") == 1 and l1ss_walk.count("shiba_cfg_word(") == 2
assert [line.strip() for line in ext_walk.splitlines() if "shiba_cfg_word(" in line] == [
    "ret = shiba_cfg_word(regs, PCI_COMMAND, &word);",
    "ret = shiba_cfg_word(regs, PCI_VENDOR_ID, &word);",
    "ret = shiba_cfg_word(regs, pos, &word);"]
assert source.count("shiba_cfg_readback(regs,") == 5
start = source.index("static bool shiba_rrs_matches(")
checks = source[start:source.index("static int shiba_bridge_size(", start)]
assert "PCI_EXP_RTSTA" not in checks and "regs->cfg" not in checks
assert "writew(" not in checks and "writel(" not in checks and "PCI_PM_CTRL_NO_SOFT_RESET" in checks
rrs = source[source.index("static int shiba_root_body("):source.index("static bool shiba_intx_matches(")]
assert "void __iomem *addr = regs->bridge + SHIBA_EXP_CAP + PCI_EXP_RTCTL;" in rrs
assert "u16 enable = PCI_EXP_RTCTL_RRS_SVE;" in rrs
assert rrs.count("writew(") == 3 and "writel(" not in rrs
assert "PCI_EXP_RTSTA" not in rrs and "regs->cfg +" not in rrs
start = source.index("static bool shiba_intx_matches(")
intx = source[start:source.index("static int shiba_cfg_guard(", start)]
assert "void __iomem *addr = regs->bridge + PCI_COMMAND;" in intx
assert intx.count("writew(") == 3 and "writel(" not in intx
assert "regs->cfg +" not in intx and "PCI_COMMAND_MEMORY" not in intx
assert [line.strip() for line in source.splitlines() if "writew(" in line] == [
    "writew(probe, addr);", "writew(saved, addr);", "writew(saved, addr);",
    "writew(PCI_BRIDGE_CTL_SERR, addr);", "writew(0, addr);", "writew(0, addr);",
    "writew(enable, addr);", "writew(0, addr);", "writew(0, addr);",
    "writew(PCI_COMMAND_INTX_DISABLE, addr);", "writew(0, addr);", "writew(0, addr);",
    "writew(target[i], regs->cfg + SHIBA_EP_PM_CAP + PCI_PM_CTRL);",
    "writew(0, regs->cfg + SHIBA_EP_LINK);",
    "writew(mask[i], regs->cfg + PCI_COMMAND);",
    "writew(PCI_EXP_LNKCTL_CCC | PCI_EXP_LNKCTL_RL, root);",
    "writew(PCI_EXP_LNKCTL_CCC, ep);", "writew(PCI_EXP_LNKCTL_CCC, root);",
    "writew(0, ep);", "writew(0, root);", "writew(0, root);",
    "writew(0, addr);", "writew(PCI_COMMAND_MEMORY, addr);",
    "writew(PCI_COMMAND_MEMORY, regs->bridge + PCI_COMMAND);", "writew(0, addr);"]
decode_cycle = source[source.index("static int shiba_decode_close_bridge("):source.rindex("static int shiba_cfg_assign(")]
assert decode_cycle.count("void __iomem *addr = regs->bridge + PCI_COMMAND;") == 1
assert decode_cycle.count("void __iomem *addr = regs->cfg + PCI_COMMAND;") == 1
assert decode_cycle.count("writew(") == 4
assert source.count("if (regs->decode_pending)") == 4
assert "shiba_cfg_word(regs, offsets[i], &word)" in source[cfg:train]
assert "shiba_cfg_word(regs, pos, &word)" in source[cfg:train]
bars = source.index("static int shiba_cfg_bars")
rom_size = source[source.index("static int shiba_cfg_rom_size("):bars]
assert "void __iomem *addr = regs->cfg + PCI_ROM_ADDRESS;" in rom_size
assert re.search(r"writel\(PCI_ROM_ADDRESS_MASK, addr\);\s*mask = readl\(addr\);\s*writel\(t->rom\[0\], addr\);", rom_size)
assert "ret = shiba_cfg_pair(regs, t, restored);" in rom_size
page = source.index("static int shiba_cfg_page")
reads = source[source.index("static int shiba_cfg_read"):page]
assert "void __iomem *addr = regs->cfg + SHIBA_BAR0_WIN;" in source[page:bars]
assert "if (page != SHIBA_NCI_OOBR && page != SHIBA_NCI_EROM1)" in source[page:bars]
assert "regs->oobr_cap != SHIBA_NCI_ROUTER_CAP" in source[page:bars]
assert re.findall(r"shiba_cfg_page\(regs, t, (\w+)\);", source) == [
    "SHIBA_CHIPCOMMON", "SHIBA_CHIPCOMMON", "SHIBA_NCI_OOBR", "SHIBA_NCI_EROM1"]
assert "if (!ret && regs->page_test)" in source[cfg:train]
assign = source.index("static int shiba_assign_check", bars)
sizing = source[bars:assign]
assignment = source[assign:source.index("static void shiba_cfg_report")]
assert "void __iomem *base = regs->cfg + PCI_BASE_ADDRESS_0;" in assignment
assert "void __iomem *addr = base + 2 * count * sizeof(u32);" in assignment
assert "unsigned int i = 2 * (count - 1);" in assignment
assert "if (!ret && regs->assign_test && !regs->chipid_test)" in source[cfg:train]
assert "u32 offset = PCI_BASE_ADDRESS_0 + i * sizeof(u32);" in sizing
assert "void __iomem *addr = regs->cfg + offset;" in sizing
assert re.search(r"writel\(~0U, addr\);\s*mask = readl\(addr\);\s*writel\(saved, addr\);", sizing)
assert "if (!ret && regs->bars_test)" in source[cfg:train]
assert re.search(r"static const u32 offsets\[\] = \{\s*PCI_VENDOR_ID, PCI_COMMAND, "
                 r"PCI_CLASS_REVISION, PCI_CACHE_LINE_SIZE,\s*"
                 r"PCI_BASE_ADDRESS_0, PCI_BASE_ADDRESS_1, PCI_BASE_ADDRESS_2,\s*"
                 r"PCI_BASE_ADDRESS_3, PCI_BASE_ADDRESS_4, PCI_BASE_ADDRESS_5,\s*"
                 r"PCI_SUBSYSTEM_VENDOR_ID, PCI_CAPABILITY_LIST,\s*\};", reads)
assert "writel" not in reads
atu = source.index("static int shiba_atu_guard", restore)
assert [line.strip() for line in source[atu:cfg].splitlines() if "writel" in line] == [
    "writel(BIT(31), ctrl);", "writel(0, ctrl);",
    "writel(idle, addr);", "writel(value, base + i * sizeof(u32));",
    "writel(target, addr);", "writel(probe, addr);", "writel(saved, addr);", "writel(saved, addr);"]
mem = source[source.index("static int shiba_bridge_window(", atu):cfg]
assert "ret = shiba_atu_program(regs, true, t);" in mem
assert "ret = shiba_bridge_window(regs, t);" in assignment
assert "shiba_assign_check(regs, t, ARRAY_SIZE(t->masks) / 2" in source[atu:cfg]
assert "void __iomem *addr = regs->bridge + PCI_MEMORY_BASE;" in mem
assert "shiba_atu_undo(regs, addr, target, 0)" in mem
assert "shiba_atu_enable" not in mem
assert source[atu:cfg].count("void __iomem *ctrl = regs->outbound + 0x204;") == 2
assert "void __iomem *base = regs->outbound + 0x200;" in source[atu:cfg]
assert "static const u32 order[] = { 2, 4, 5 };" in source[atu:cfg]
for fn, value in ((source[restore:atu], "IDLE"), (source[cycle:observe], "TARGET")):
    assert [line.strip() for line in fn.splitlines() if "writel" in line] == [
        f"writel(SHIBA_GEN3_{value}, regs->dbi_eq);"]
timing = source[source.index("static int shiba_timing_write("):source.index("static int shiba_timing_restore(")]
assert "u32 offset = l1 ? SHIBA_L1_TIMING : SHIBA_AUX_CLOCK;" in timing
assert [line.strip() for line in timing.splitlines() if "writel" in line] == [
    "writel(value, regs->dbi_cap + (offset - PCI_CAPABILITY_LIST));"]
assert "writel" not in helper + source.replace(pll, "").replace(source[restore:observe], "").replace(timing, "")

types = r"""
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#define __iomem
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
typedef uint16_t u16;
typedef uint32_t u32;
"""
model = r"""
struct driver { const char *name; } host = {"exynos-ufshc"}, other = {"other"};
struct device_node { u32 phandle; } node, bank = {91}, wlan;
struct device { struct driver *driver; int locked; struct device_node *of_node; } ufs;
struct platform_device { struct device dev; } pci = { .dev.of_node = &node };
#define to_platform_device(d) ((struct platform_device *)(d))
#define ZUMA_PCIE_PHY_BYPASS BIT(0)
#define IORESOURCE_MEM 0x200
struct resource { unsigned start, size; } elbi = {0x13120000, 0x2000};
#define resource_size(r) ((r)->size)
enum fault {
    MODE_SET, BAD_NAK,
    NORMAL, CLAIM, MAP, TOP_ERR, TOP_BUSY, LOCAL_BUSY, TOP_DIFF, LOCAL_DIFF,
    PORT_CLOCK, PHY_CLOCK, HANDLES, DOMAIN, BAD_PMU, BYPASS, NO_ELBI,
    ELBI_CLAIM, ELBI_MAP, LIVE, BAD_SEL, BAD_SOFT, RESET_DIFF, PMU_DIFF, CLOCK_DIFF,
    PIN_BANK, PIN_NR, PIN_FLAGS, ALIAS, WRONG_RESET, PERST_BUSY, ENABLE_BUSY,
    EARLY_HIGH, EARLY_OUTPUT, EN_HIGH, OUT_FAIL, READ_FAIL, BAD_DIR, LATE_HIGH,
    LATE_ENABLE, RESTORE_FAIL, INPUT_HIGH, SOFT_ACTIVE, SETUP_OTHER,
};
static enum fault fault;
static int active, refs, claimed, mapped, passes, reads, checks, reserved, attached, controls;
static unsigned char mem[0x4000], regs[0x2000];
static int changed = -1;
static int bad_control, unstable_control;
static bool setup;
static bool shiba_cell(struct device_node *np, const char *key, u32 want)
{
    if (np == &bank) return !strcmp(key, "#gpio-cells") && want == 2;
    assert(np == &node && !want);
    if (!strcmp(key, "pcie-clk-num")) return fault != PORT_CLOCK;
    assert(!strcmp(key, "phy-clk-num"));
    return fault != PHY_CLOCK;
}
static bool of_property_present(struct device_node *np, const char *key)
{
    if (np == &bank) return !strcmp(key, "gpio-controller");
    assert(np == &node);
    if (!strcmp(key, "pcie,wlan-gpios")) return fault == ALIAS;
    if (!strcmp(key, "clocks")) return fault == HANDLES;
    assert(!strcmp(key, "power-domains"));
    return fault == DOMAIN;
}
static int shiba_wlan_check(struct platform_device *p, unsigned *val)
{
    assert(p == &pci && pci.dev.locked && ufs.locked && refs && !reserved && !attached);
    assert(mapped && claimed && reads == 42);
    checks++;
    *val = fault == BYPASS || (fault == PMU_DIFF && checks == 2);
    return fault == BAD_PMU ? -EIO : 0;
}
static struct resource *platform_get_resource_byname(struct platform_device *p, int type,
                                                      const char *name)
{
    assert(p == &pci && type == IORESOURCE_MEM && !strcmp(name, "elbi"));
    assert(checks == 1);
    return fault == NO_ELBI ? NULL : &elbi;
}
static int device_trylock(struct device *d)
{
    if (d->locked)
        return 0;
    d->locked = 1;
    return 1;
}
static void device_unlock(struct device *d)
{
    assert(d->locked == 1 && !refs && !claimed && !mapped);
    d->locked = 0;
}
static int pm_runtime_get_if_active(struct device *d)
{
    assert(pci.dev.locked && ufs.locked && d == &ufs && !refs);
    assert(!pci.dev.driver && ufs.driver == &host);
    refs = active > 0;
    return active;
}
static void pm_runtime_put_noidle(struct device *d)
{
    assert(d == &ufs && refs == 1 && !mapped && !claimed);
    refs--;
}
static int request_mem_region(unsigned base, unsigned len, const char *name)
{
    if (base == elbi.start) {
        assert(mapped && claimed && refs && !reserved && checks == 1);
        assert(len == sizeof(regs) && !strcmp(name, "shiba-wlan-elbi"));
        return reserved = fault != ELBI_CLAIM;
    }
    assert(base == 0x13000000 && len == sizeof(mem) && !claimed && refs);
    assert(!strcmp(name, "shiba-wlan-clocks"));
    return claimed = fault != CLAIM;
}
static void *ioremap(unsigned base, unsigned len)
{
    if (base == elbi.start) {
        assert(mapped && reserved && !attached && len == sizeof(regs));
        attached = fault != ELBI_MAP;
        return attached ? regs : NULL;
    }
    assert(base == 0x13000000 && len == sizeof(mem) && claimed && !mapped);
    mapped = fault != MAP;
    return mapped ? mem : NULL;
}
static void iounmap(void *base)
{
    if (base == regs) {
        assert(attached && reserved && mapped);
        attached = 0;
        return;
    }
    assert(mapped && base == mem && claimed);
    mapped = 0;
}
static void release_mem_region(unsigned base, unsigned len)
{
    if (base == elbi.start) {
        assert(reserved && !attached && len == sizeof(regs));
        reserved = 0;
        return;
    }
    assert(base == 0x13000000 && len == sizeof(mem) && claimed && !mapped);
    claimed = 0;
}
static int shiba_wlan_top_sample(struct shiba_wlan_top *s)
{
    assert(mapped && claimed && refs && !reserved && passes < 3);
    passes++;
    *s = (struct shiba_wlan_top) {
        .noc_mux = changed == 0,
        .noc_div = fault == TOP_BUSY ? BIT(16) : (changed != 1),
        .noc_gate = changed == 2 ? 0 : BIT(21),
        .pcie_mux = changed == 3,
        .pcie_div = changed == 4,
        .pcie_gate = fault == TOP_DIFF ? (unsigned)passes : (changed == 5 ? 0 : BIT(21)),
    };
    return fault == TOP_ERR ? -ENODEV : 0;
}
static u32 readl(void *p)
{
    if (attached) {
        const unsigned local[] = {0x54, 0x3a0, 0x3a4, 0x80, 0x3d8};
        const int count = setup ? 5 : 3;
#ifdef CONFIG_SHIBA_WLAN_RELEASE_TEST
        if (setup && controls >= 10) {
            assert(checks == 1 && controls < 12 && reserved && mapped && refs);
            assert(p == regs + 0x3bc);
            if (++controls == bad_control) return ~0U;
            return (fault == MODE_SET ? 0x11U : 0U) ^ (controls == unstable_control);
        }
#endif
        const int index = controls % count;
        assert(checks == 1 && controls < 2 * count && reserved && mapped && refs);
        assert(p == regs + local[index]);
        controls++;
        if (controls == bad_control) return ~0U;
        if (!index) return fault == LIVE;
        if (index == 1) return fault == BAD_SEL ? ~0U : fault == WRONG_RESET ? 2 : 0;
        if (index >= 3) {
            assert(setup);
            u32 val = fault == SETUP_OTHER ? 0 : index == 3 ? 4 : 1;
#ifdef CONFIG_SHIBA_WLAN_RELEASE_TEST
            if (index == 4 && fault != BAD_NAK) val = 0;
#endif
            return val ^ (controls == unstable_control);
        }
        if (fault == BAD_SOFT) return ~0U;
        return fault == SOFT_ACTIVE || (fault == RESET_DIFF && controls > count) ? 13 : 15;
    }
    const unsigned offsets[21] = {
        0x610, 0x620, 0x1800, 0x201c, 0x2020, 0x2088, 0x208c, 0x2090,
        0x2094, 0x209c, 0x20d4, 0x20d8, 0x20dc, 0x3000, 0x3058,
        0x3060, 0x306c, 0x3070, 0x2098, 0x3068, 0x3074,
    };
    unsigned offset = offsets[reads % 21];
    assert(mapped && refs && reads / 21 + 1 == passes && p == mem + offset);
    reads++;
    if (fault == LOCAL_BUSY && offset == 0x620)
        return BIT(16);
    u32 value = offset < 0x1800 ? 0x10 : offset == 0x1800 ? 1 : offset < 0x3000 ? BIT(21) : 2;
    return value ^ (changed == 6 + (reads - 1) % 21 || (fault == LOCAL_DIFF && reads == 42)
                    || (fault == CLOCK_DIFF && reads == 63));
}
"""
pins = r"""
#define __free(x)
#define IS_ERR(d) ((d) == NULL)
#define PTR_ERR(d) (-EBUSY)
#define pr_err(...) ((void)0)
#define GPIO_LINE_DIRECTION_IN 1
#define GPIO_LINE_DIRECTION_OUT 0
#define GPIOD_ASIS 0
struct gpio_desc { int taken; } reset, enable;
static int output, restored, slept, gets;
static struct device_node *of_find_node_by_path(const char *path)
{
    assert(!strcmp(path, "/pinctrl@13040000/gph3"));
    return &bank;
}
static struct device_node *of_get_child_by_name(struct device_node *np, const char *name)
{
    assert(np == &node && !strcmp(name, "wlan"));
    return &wlan;
}
static int of_property_count_u32_elems(struct device_node *np, const char *key)
{
    assert(np == &node || np == &wlan);
    assert(key);
    return 3;
}
static int of_property_read_u32_array(struct device_node *np, const char *key, u32 *v, int n)
{
    assert(n == 3);
    assert((np == &node && (!strcmp(key, "gpios") || !strcmp(key, "pcie,wlan-gpio"))) ||
           (np == &wlan && !strcmp(key, "wl_reg_on")));
    v[0] = bank.phandle + (fault == PIN_BANK && np == &wlan);
    v[1] = !strcmp(key, "gpios") ? (fault == PIN_NR) : 4;
    v[2] = fault != PIN_FLAGS;
    return 0;
}
static struct gpio_desc *gpiod_get(struct device *dev, const char *id, int flags)
{
    assert(dev == &pci.dev && pci.dev.locked && ufs.locked && refs);
    assert(!mapped && !attached && checks == 2 && passes == 3 && controls == 6);
    assert(flags == GPIOD_ASIS);
    gets++;
    if (id) {
        assert(!strcmp(id, "pcie,wlan") && !enable.taken);
        if (fault == ENABLE_BUSY) return NULL;
        enable.taken = 1;
        return &enable;
    }
    assert(enable.taken && !reset.taken);
    if (fault == PERST_BUSY) return NULL;
    reset.taken = 1;
    return &reset;
}
static void gpiod_put(struct gpio_desc *d)
{
    assert(d->taken && (d == &reset || !reset.taken));
    d->taken = 0;
}
static int gpiod_get_direction(struct gpio_desc *d)
{
    assert(d->taken);
    if (d == &enable) return 1;
    if (fault == EARLY_OUTPUT) return 0;
    if (output && !restored) return fault == BAD_DIR;
    return 1;
}
static int gpiod_get_raw_value_cansleep(struct gpio_desc *d)
{
    assert(d->taken);
    if (d == &enable) return fault == EN_HIGH || (slept && fault == LATE_ENABLE);
    if (!output) return fault == EARLY_HIGH;
    if (restored) return fault == INPUT_HIGH;
    if (fault == READ_FAIL) return -EIO;
    return slept && fault == LATE_HIGH;
}
static int gpiod_direction_output_raw(struct gpio_desc *d, int level)
{
    assert(d == &reset && reset.taken && enable.taken && !output && level == 0);
    output++;
    return fault == OUT_FAIL ? -EIO : 0;
}
static void msleep(int delay)
{
    assert(delay == 100 && output && !restored && !slept);
    slept++;
}
static int gpiod_direction_input(struct gpio_desc *d)
{
    assert(d == &reset && reset.taken && output && !restored);
    restored++;
    return fault == RESTORE_FAIL ? -EIO : 0;
}
"""
cases = r"""
static void test(enum fault mode, int error, int expected)
{
    int plock = pci.dev.locked, ulock = ufs.locked;
    struct shiba_wlan_clocks s;
    fault = mode;
    passes = reads = 0;
    assert(shiba_wlan_capture(&pci.dev, &ufs, &s, NULL, false) == error);
    assert(!checks && !reserved && !attached && !controls);
    assert(pci.dev.locked == plock && ufs.locked == ulock);
    assert(!refs && !mapped && !claimed && reads == expected);
    if (!error)
        assert(s.top.noc_div == 1 && s.local[17] == 2);
}
static void test_elbi(enum fault mode, int error, int expected)
{
    struct shiba_wlan_clocks s;
    struct shiba_wlan_elbi result;
    fault = mode;
    checks = controls = reads = passes = gets = 0;
    enum shiba_wlan_action action = setup ? SHIBA_WLAN_SETUP : SHIBA_WLAN_OBSERVE;
    assert(shiba_wlan_capture(&pci.dev, &ufs, &s, &result, action) == error);
    assert(!gets);
    assert(!refs && !mapped && !claimed && !reserved && !attached);
    assert(!pci.dev.locked && !ufs.locked && controls == expected);
    if (changed >= 0) assert(!checks);
    if (!error) {
        assert(checks == 2 && passes == 3 && reads == 63);
        assert(!result.ltssm_enable && !result.linkdown_reset && result.soft_reset == 15);
        if (setup) {
            assert(result.device_type == (mode == SETUP_OTHER ? 0 : 4));
#ifdef CONFIG_SHIBA_WLAN_RELEASE_TEST
            assert(!result.slv_pend_sel_nak && result.exit_mode == (mode == MODE_SET ? 0x11U : 0U));
#else
            assert(result.slv_pend_sel_nak == (mode == SETUP_OTHER ? 0 : 1));
#endif
        }
    }
}
static void test_perst(enum fault mode, int error, int count, int drives, int holds)
{
    struct shiba_wlan_clocks s;
    struct shiba_wlan_elbi result;
    fault = mode;
    checks = controls = reads = passes = gets = output = slept = restored = 0;
    assert(shiba_wlan_capture(&pci.dev, &ufs, &s, &result, true) == error);
    assert(!pci.dev.locked && !ufs.locked && !refs && !mapped && !reserved);
    assert(!reset.taken && !enable.taken && gets == count);
    assert(output == drives && restored == drives && slept == holds);
}
int main(void)
{
    active = 1;
    test(NORMAL, -EBUSY, 0);
    ufs.driver = &other;
    test(NORMAL, -EBUSY, 0);
    ufs.driver = &host;
    pci.dev.driver = &other;
    test(NORMAL, -EBUSY, 0);
    pci.dev.driver = NULL;
    pci.dev.locked = 1;
    test(NORMAL, -EBUSY, 0);
    pci.dev.locked = 0;
    ufs.locked = 1;
    test(NORMAL, -EBUSY, 0);
    ufs.locked = 0;
    active = 0;
    test(NORMAL, -EAGAIN, 0);
    active = -EINVAL;
    test(NORMAL, -EINVAL, 0);
    active = 1;
    test(CLAIM, -EBUSY, 0);
    test(MAP, -ENOMEM, 0);
    test(TOP_ERR, -ENODEV, 0);
    test(TOP_BUSY, -EAGAIN, 0);
    test(LOCAL_BUSY, -EAGAIN, 21);
    test(TOP_DIFF, -EAGAIN, 42);
    test(LOCAL_DIFF, -EAGAIN, 42);
    test(NORMAL, 0, 42);
    active = 0;
    test_elbi(NORMAL, -EAGAIN, 0);
    active = 1;
    for (changed = 0; changed < 27; changed++) test_elbi(NORMAL, -EAGAIN, 0);
    changed = -1;
    test_elbi(PORT_CLOCK, -ENODEV, 0);
    test_elbi(PHY_CLOCK, -ENODEV, 0);
    test_elbi(HANDLES, -ENODEV, 0);
    test_elbi(DOMAIN, -ENODEV, 0);
    test_elbi(BAD_PMU, -EIO, 0);
    test_elbi(BYPASS, -EBUSY, 0);
    test_elbi(NO_ELBI, -ENODEV, 0);
    test_elbi(ELBI_CLAIM, -EBUSY, 0);
    test_elbi(ELBI_MAP, -ENOMEM, 0);
    test_elbi(LIVE, -EBUSY, 1);
    test_elbi(BAD_SEL, -EIO, 2);
    test_elbi(BAD_SOFT, -EIO, 3);
    test_elbi(RESET_DIFF, -EAGAIN, 6);
    test_elbi(PMU_DIFF, -EAGAIN, 6);
    test_elbi(CLOCK_DIFF, -EAGAIN, 6);
    test_elbi(NORMAL, 0, 6);
    setup = true;
#ifdef CONFIG_SHIBA_WLAN_RELEASE_TEST
    const int total = 12;
    test_elbi(MODE_SET, 0, total);
    test_elbi(SETUP_OTHER, -EBUSY, 10);
    test_elbi(BAD_NAK, -EBUSY, 10);
#else
    const int total = 10;
    test_elbi(SETUP_OTHER, 0, 10);
#endif
    test_elbi(NORMAL, 0, total);
    test_elbi(BYPASS, -EBUSY, 0);
    test_elbi(LIVE, -EBUSY, 1);
    test_elbi(WRONG_RESET, -EBUSY, 3);
    test_elbi(SOFT_ACTIVE, -EBUSY, 3);
    test_elbi(RESET_DIFF, -EBUSY, 8);
    test_elbi(PMU_DIFF, -EAGAIN, total);
    test_elbi(CLOCK_DIFF, -EAGAIN, total);
    for (changed = 0; changed < 27; changed++) test_elbi(NORMAL, -EAGAIN, 0);
    changed = -1;
    for (bad_control = 1; bad_control <= total; bad_control++)
        test_elbi(NORMAL, bad_control == 1 || bad_control == 6 ? -EBUSY : -EIO, bad_control);
    bad_control = 0;
    for (unstable_control = 9; unstable_control <= 10; unstable_control++)
        test_elbi(NORMAL, -EAGAIN, 10);
    for (unstable_control = 11; unstable_control <= total; unstable_control++)
        test_elbi(NORMAL, -EAGAIN, total);
    unstable_control = 0;
    setup = false;
    assert(!gets);
    for (changed = 0; changed < 27; changed++) test_perst(NORMAL, -EAGAIN, 0, 0, 0);
    changed = -1;
    test_perst(BYPASS, -EBUSY, 0, 0, 0);
    test_perst(LIVE, -EBUSY, 0, 0, 0);
    test_perst(CLOCK_DIFF, -EAGAIN, 0, 0, 0);
    test_perst(PMU_DIFF, -EAGAIN, 0, 0, 0);
    test_perst(WRONG_RESET, -ENODEV, 0, 0, 0);
    test_perst(PIN_BANK, -ENODEV, 0, 0, 0);
    test_perst(PIN_NR, -ENODEV, 0, 0, 0);
    test_perst(PIN_FLAGS, -ENODEV, 0, 0, 0);
    test_perst(ALIAS, -ENODEV, 0, 0, 0);
    test_perst(ENABLE_BUSY, -EBUSY, 1, 0, 0);
    test_perst(PERST_BUSY, -EBUSY, 2, 0, 0);
    test_perst(EARLY_OUTPUT, -EBUSY, 2, 0, 0);
    test_perst(EARLY_HIGH, -EBUSY, 2, 0, 0);
    test_perst(EN_HIGH, -EBUSY, 2, 0, 0);
    test_perst(OUT_FAIL, -EIO, 2, 1, 0);
    test_perst(BAD_DIR, -EBUSY, 2, 1, 0);
    test_perst(READ_FAIL, -EIO, 2, 1, 0);
    test_perst(LATE_HIGH, -EBUSY, 2, 1, 1);
    test_perst(LATE_ENABLE, -EBUSY, 2, 1, 1);
    test_perst(RESTORE_FAIL, -EIO, 2, 1, 1);
    test_perst(INPUT_HIGH, -EBUSY, 2, 1, 1);
    test_perst(NORMAL, 0, 2, 1, 1);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "clocks"
    for flags in ([], ["-DCONFIG_SHIBA_WLAN_RELEASE_TEST"]):
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", *flags, "-x", "c", "-", "-o", exe],
                       input=types + top + model + pins + body + cases, text=True, check=True)
        subprocess.run([exe], check=True)
print("WLAN clock and ELBI reads passed ownership, PM, 27 clock changes, isolation and PERST rollback tests.")
print("Paired ELBI setup reads passed register failures, unstable values and idle L1 mode checks.")

action = source[source.index("enum shiba_wlan_action {"):source.index("#ifdef CONFIG_SHIBA_WLAN_PHY_TEST", source.index("enum shiba_wlan_action {"))]
setter = source[source.index("static int shiba_wlan_trigger"):source.index("DEFINE_DEBUGFS_ATTRIBUTE")]
phy_setter = source[source.index("static int shiba_wlan_phy_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_phy_fops")]
pll_setter = source[source.index("static int shiba_wlan_pll_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_pll_fops")]
state_setter = source[source.index("static int shiba_wlan_state_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_state_fops")]
level_setter = source[source.index("static int shiba_wlan_level_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_level_fops")]
joint_setter = source[source.index("static int shiba_wlan_joint_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_joint_fops")]
input_setter = source[source.index("static int shiba_wlan_input_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_input_fops")]
gate_setter = source[source.index("static int shiba_wlan_gate_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_gate_fops")]
source_setter = source[source.index("static int shiba_wlan_source_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_source_fops")]
reset_setter = source[source.index("static int shiba_wlan_reset_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_reset_fops")]
down_setter = source[source.index("static int shiba_wlan_down_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_down_fops")]
cal_setter = source[source.index("static int shiba_wlan_cal_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_cal_fops")]
l2_setter = source[source.index("static int shiba_wlan_l2_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_l2_fops")]
exit_setter = source[source.index("static int shiba_wlan_exit_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_exit_fops")]
gating_setter = source[source.index("static int shiba_wlan_gating_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_gating_fops")]
cap_setter = source[source.index("static int shiba_wlan_cap_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_cap_fops")]
eq_setter = source[source.index("static int shiba_wlan_eq_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_eq_fops")]
cal_eq_setter = source[source.index("static int shiba_wlan_cal_eq_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_cal_eq_fops")]
eq_cycle_setter = source[source.index("static int shiba_wlan_eq_cycle_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_eq_cycle_fops")]
hold_setter = source[source.index("static int shiba_wlan_hold_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_hold_fops")]
sequence_setter = source[source.index("static int shiba_wlan_sequence_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_sequence_fops")]
power_setter = source[source.index("static int shiba_wlan_power_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_power_fops")]
clkreq_setter = source[source.index("static int shiba_wlan_clkreq_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_clkreq_fops")]
powered_setter = source[source.index("static int shiba_wlan_powered_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_powered_fops")]
powered_reset_setter = source[source.index("static int shiba_wlan_powered_reset_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_powered_reset_fops")]
powered_cal_setter = source[source.index("static int shiba_wlan_powered_cal_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_powered_cal_fops")]
powered_sequence_setter = source[source.index("static int shiba_wlan_powered_sequence_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_powered_sequence_fops")]
retain_setter = source[source.index("static int shiba_wlan_retain_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_retain_fops")]
release_setter = source[source.index("static int shiba_wlan_release_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_release_fops")]
mode_setter = source[source.index("static int shiba_wlan_mode_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_mode_fops")]
linkdown_setter = source[source.index("static int shiba_wlan_linkdown_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_linkdown_fops")]
pending_setter = source[source.index("static int shiba_wlan_pending_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_pending_fops")]
qch_setter = source[source.index("static int shiba_wlan_qch_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_qch_fops")]
mnak_setter = source[source.index("static int shiba_wlan_mnak_set"):source.index("DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_mnak_fops")]
port_setter = source[source.index("static int shiba_wlan_root_port_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_root_port_fops")]
cal_port_setter = source[source.index("static int shiba_wlan_port_cal_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_port_cal_fops")]
timing_port_setter = source[source.index("static int shiba_wlan_port_timing_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_port_timing_fops")]
link_state_setter = source[source.index("static int shiba_wlan_link_state_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_link_state_fops")]
bridge_setter = source[source.index("static int shiba_wlan_bridge_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_bridge_fops")]
train_setter = source[source.index("static int shiba_wlan_train_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_train_fops")]
route_setter = source[source.index("static int shiba_wlan_route_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_route_fops")]
id_setter = source[source.index("static int shiba_wlan_id_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_id_fops")]
header_setter = source[source.index("static int shiba_wlan_header_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_header_fops")]
inventory_setter = source[source.index("static int shiba_wlan_inventory_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_inventory_fops")]
caps_setter = source[source.index("static int shiba_wlan_caps_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_caps_fops")]
rom_setter = source[source.index("static int shiba_wlan_rom_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_rom_fops")]
rom_size_setter = source[source.index("static int shiba_wlan_rom_size_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_rom_size_fops")]
extcfg_setter = source[source.index("static int shiba_wlan_extcfg_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_extcfg_fops")]
extcaps_setter = source[source.index("static int shiba_wlan_extcaps_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_extcaps_fops")]
pcie_ctl_setter = source[source.index("static int shiba_wlan_pcie_ctl_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_pcie_ctl_fops")]
rcb_setter = source[source.index("static int shiba_wlan_rcb_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_rcb_fops")]
ep_intx_setter = source[source.index("static int shiba_wlan_ep_intx_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_ep_intx_fops")]
common_clock_setter = source[source.index("static int shiba_wlan_common_clock_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_common_clock_fops")]
retrain_setter = source[source.index("static int shiba_wlan_retrain_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_retrain_fops")]
l1ss_setter = source[source.index("static int shiba_wlan_l1ss_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_l1ss_fops")]
pci_read_setter = source[source.index("static int shiba_wlan_pci_read_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_pci_read_fops")]
pci_ext_setter = source[source.index("static int shiba_wlan_pci_trigger"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_pci_ext_fops")]
pci_vc_setter = source[source.index("static int shiba_wlan_pci_vc_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_pci_vc_fops")]
root_setup_setter = source[source.index("static int shiba_wlan_root_setup_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_root_setup_fops")]
root_scan_setter = source[source.index("static int shiba_wlan_root_scan_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_root_scan_fops")]
ep_scan_setter = source[source.index("static int shiba_wlan_ep_scan_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_ep_scan_fops")]
live_scan_setter = source[source.index("static int shiba_run_live_scan"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_live_scan_fops")]
pme_setter = source[source.index("static int shiba_wlan_pme_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_pme_fops")]
selector_setter = source[source.index("static int shiba_wlan_selector_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_selector_fops")]
page_setter = source[source.index("static int shiba_wlan_page_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_page_fops")]
chipid_setter = source[source.index("static int shiba_wlan_chipid_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_chipid_fops")]
erom_setter = source[source.index("static int shiba_wlan_erom_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_erom_fops")]
oobr_setter = source[source.index("static int shiba_wlan_oobr_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_oobr_fops")]
coreinfo_setter = source[source.index("static int shiba_wlan_coreinfo_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_coreinfo_fops")]
erom1_setter = source[source.index("static int shiba_wlan_erom1_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_erom1_fops")]
erom2_setter = source[source.index("static int shiba_wlan_erom2_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_erom2_fops")]
erom2_cores_setter = source[source.index("static int shiba_wlan_erom2_cores_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_erom2_cores_fops")]
oobr_cores_setter = source[source.index("static int shiba_wlan_oobr_cores_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_oobr_cores_fops")]
bars_setter = source[source.index("static int shiba_wlan_bars_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_bars_fops")]
assign_setter = source[source.index("static int shiba_wlan_assign_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_assign_fops")]
layout_setter = source[source.index("static int shiba_wlan_layout_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_layout_fops")]
decode_setter = source[source.index("static int shiba_wlan_decode_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_decode_fops")]
windows_setter = source[source.index("static int shiba_wlan_windows_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_windows_fops")]
atu_stage_setter = source[source.index("static int shiba_wlan_atu_stage_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_atu_stage_fops")]
atu_toggle_setter = source[source.index("static int shiba_wlan_atu_toggle_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_atu_toggle_fops")]
bridge_mem_setter = source[source.index("static int shiba_wlan_bridge_mem_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_bridge_mem_fops")]
bridge_size_setter = source[source.index("static int shiba_wlan_bridge_size_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_bridge_size_fops")]
bridge_serr_setter = source[source.index("static int shiba_wlan_bridge_serr_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_bridge_serr_fops")]
bridge_rrs_setter = source[source.index("static int shiba_wlan_bridge_rrs_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_bridge_rrs_fops")]
bridge_intx_setter = source[source.index("static int shiba_wlan_bridge_intx_set"):source.index(
    "DEFINE_DEBUGFS_ATTRIBUTE(shiba_wlan_bridge_intx_fops")]
once = r"""
#include <stdatomic.h>
typedef uint64_t u64;
typedef atomic_int atomic_t;
#define ATOMIC_INIT(x) (x)
#define atomic_xchg atomic_exchange
#define pr_info(...) (successes++)
#define pr_err(...) (errors++)
static int calls, successes, errors;
static int aspm_configured, aspm_enabled;
#define IS_ENABLED(x) aspm_configured
#define pcie_aspm_support_enabled() aspm_enabled
struct shiba_wlan_clocks { u32 dummy; };
struct shiba_wlan_elbi { u32 dummy; };
static int scans;
#define DEFINE_DEBUGFS_ATTRIBUTE(...)
static int rescan, missing;
static struct { bool removed; } shiba_root, shiba_ep;
static void pci_lock_rescan_remove(void) { assert(!rescan++); }
static void pci_unlock_rescan_remove(void) { assert(rescan-- == 1); }
static int shiba_root_enumerate(void)
{
    assert((ACTION == SHIBA_WLAN_ROOT_SCAN || ACTION == SHIBA_WLAN_EP_SCAN) && calls == 1 && !RESULT && !scans);
    scans++;
    return 0;
}
static int shiba_wlan_sample(struct shiba_wlan_clocks *c, struct shiba_wlan_elbi *e, enum shiba_wlan_action test)
{
    assert(c && e && test == ACTION && !calls);
    assert(rescan == (test == SHIBA_WLAN_LIVE_SCAN || test == SHIBA_WLAN_CLAIM ||
                      test == SHIBA_WLAN_MATCH || test == SHIBA_WLAN_OWNED_LAYOUT ||
                      test == SHIBA_WLAN_OWNED_DECODE || test == SHIBA_WLAN_OWNED_CHIPID ||
                      test == SHIBA_WLAN_LIVE_CONFIG));
    if (rescan && !RESULT) {
        shiba_root.removed = missing != 'r';
        shiba_ep.removed = missing != 'e';
    }
    calls++;
    return RESULT;
}
"""
trigger = r"""
int main(int argc, char **argv)
{
    if (argc == 2) missing = argv[1][0];
    assert(shiba_wlan_pci_vc_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_root_setup_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_root_scan_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_ep_scan_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_live_scan_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_claim_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_match_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_owned_layout_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_owned_decode_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_owned_chipid_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_live_config_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_pci_ext_set(NULL, 1) == -EOPNOTSUPP);
    aspm_configured = aspm_enabled = 1;
    assert(shiba_wlan_pci_vc_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_root_setup_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_root_scan_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_ep_scan_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_live_scan_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_claim_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_match_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_owned_layout_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_owned_decode_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_owned_chipid_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_live_config_set(NULL, 1) == -EOPNOTSUPP);
    assert(shiba_wlan_pci_ext_set(NULL, 1) == -EOPNOTSUPP);
    assert(!calls);
    aspm_enabled = 0;
    assert(shiba_wlan_perst_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_perst_set(NULL, 2) == -EINVAL);
    assert(!calls);
    assert(shiba_wlan_phy_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_pll_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_state_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_level_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_joint_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_input_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_input_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_gate_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_source_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_reset_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_reset_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_down_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_cal_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_l2_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_exit_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_gating_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_cap_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_eq_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_cal_eq_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_eq_cycle_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_hold_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_sequence_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_power_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_clkreq_set(NULL, 2) == -EINVAL);
    assert(shiba_wlan_powered_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_powered_reset_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_powered_cal_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_powered_sequence_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_retain_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_release_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_mode_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_linkdown_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_pending_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_qch_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_mnak_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_root_port_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_port_cal_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_port_timing_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_link_state_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_bridge_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_train_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_route_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_id_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_header_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_inventory_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_caps_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_rom_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_rom_size_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_extcfg_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_extcaps_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_pcie_ctl_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_rcb_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_ep_intx_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_common_clock_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_retrain_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_l1ss_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_pci_read_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_pci_vc_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_root_setup_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_root_scan_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_ep_scan_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_live_scan_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_claim_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_match_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_owned_layout_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_owned_decode_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_owned_chipid_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_live_config_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_pci_ext_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_pme_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_selector_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_page_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_chipid_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_erom_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_oobr_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_coreinfo_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_erom1_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_erom2_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_erom2_cores_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_oobr_cores_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_bars_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_assign_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_layout_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_decode_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_windows_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_atu_stage_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_atu_toggle_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_bridge_mem_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_bridge_size_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_bridge_serr_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_bridge_rrs_set(NULL, 0) == -EINVAL);
    assert(shiba_wlan_bridge_intx_set(NULL, 0) == -EINVAL);
    if (ACTION == SHIBA_WLAN_GATE)
        assert(shiba_wlan_gate_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_SOURCE)
        assert(shiba_wlan_source_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_RESET)
        assert(shiba_wlan_reset_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_DOWN)
        assert(shiba_wlan_down_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_CAL)
        assert(shiba_wlan_cal_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_L2)
        assert(shiba_wlan_l2_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EXIT)
        assert(shiba_wlan_exit_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_GATING)
        assert(shiba_wlan_gating_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_DBI_CAP)
        assert(shiba_wlan_cap_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_DBI_EQ)
        assert(shiba_wlan_eq_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_CAL_EQ)
        assert(shiba_wlan_cal_eq_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EQ_CYCLE)
        assert(shiba_wlan_eq_cycle_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_L2_HOLD)
        assert(shiba_wlan_hold_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_SEQUENCE)
        assert(shiba_wlan_sequence_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_POWER)
        assert(shiba_wlan_power_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_CLKREQ)
        assert(shiba_wlan_clkreq_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_POWERED_SOURCE)
        assert(shiba_wlan_powered_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_POWERED_RESET)
        assert(shiba_wlan_powered_reset_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_POWERED_CAL)
        assert(shiba_wlan_powered_cal_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_RETAIN)
        assert(shiba_wlan_retain_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_RELEASE)
        assert(shiba_wlan_release_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_MODE)
        assert(shiba_wlan_mode_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_LINKDOWN)
        assert(shiba_wlan_linkdown_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PENDING)
        assert(shiba_wlan_pending_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_QCH)
        assert(shiba_wlan_qch_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_MNAK)
        assert(shiba_wlan_mnak_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ROOT_PORT)
        assert(shiba_wlan_root_port_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PORT_CAL)
        assert(shiba_wlan_port_cal_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PORT_TIMING)
        assert(shiba_wlan_port_timing_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_LINK_STATE)
        assert(shiba_wlan_link_state_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_BRIDGE)
        assert(shiba_wlan_bridge_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_TRAIN)
        assert(shiba_wlan_train_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ROUTE)
        assert(shiba_wlan_route_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ID)
        assert(shiba_wlan_id_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_HEADER)
        assert(shiba_wlan_header_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_INVENTORY)
        assert(shiba_wlan_inventory_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_CAPS)
        assert(shiba_wlan_caps_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ROM)
        assert(shiba_wlan_rom_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ROM_SIZE)
        assert(shiba_wlan_rom_size_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EXTCFG)
        assert(shiba_wlan_extcfg_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EXTCAPS)
        assert(shiba_wlan_extcaps_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PCIE_CTL)
        assert(shiba_wlan_pcie_ctl_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_RCB)
        assert(shiba_wlan_rcb_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EP_INTX)
        assert(shiba_wlan_ep_intx_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_COMMON_CLOCK)
        assert(shiba_wlan_common_clock_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_RETRAIN)
        assert(shiba_wlan_retrain_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_L1SS)
        assert(shiba_wlan_l1ss_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PCI_READ)
        assert(shiba_wlan_pci_read_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PCI_VC)
        assert(shiba_wlan_pci_vc_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ROOT_SETUP)
        assert(shiba_wlan_root_setup_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ROOT_SCAN)
        assert(shiba_wlan_root_scan_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EP_SCAN)
        assert(shiba_wlan_ep_scan_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_LIVE_SCAN)
        assert(shiba_wlan_live_scan_set(NULL, 1) == (missing ? -EIO : RESULT));
    else if (ACTION == SHIBA_WLAN_CLAIM)
        assert(shiba_wlan_claim_set(NULL, 1) == (missing ? -EIO : RESULT));
    else if (ACTION == SHIBA_WLAN_MATCH)
        assert(shiba_wlan_match_set(NULL, 1) == (missing ? -EIO : RESULT));
    else if (ACTION == SHIBA_WLAN_OWNED_DECODE)
        assert(shiba_wlan_owned_decode_set(NULL, 1) == (missing ? -EIO : RESULT));
    else if (ACTION == SHIBA_WLAN_OWNED_CHIPID)
        assert(shiba_wlan_owned_chipid_set(NULL, 1) == (missing ? -EIO : RESULT));
    else if (ACTION == SHIBA_WLAN_LIVE_CONFIG)
        assert(shiba_wlan_live_config_set(NULL, 1) == (missing ? -EIO : RESULT));
    else if (ACTION == SHIBA_WLAN_OWNED_LAYOUT)
        assert(shiba_wlan_owned_layout_set(NULL, 1) == (missing ? -EIO : RESULT));
    else if (ACTION == SHIBA_WLAN_PCI_EXT)
        assert(shiba_wlan_pci_ext_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PME)
        assert(shiba_wlan_pme_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_SELECTOR)
        assert(shiba_wlan_selector_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PAGE)
        assert(shiba_wlan_page_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_CHIPID)
        assert(shiba_wlan_chipid_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EROM)
        assert(shiba_wlan_erom_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_OOBR)
        assert(shiba_wlan_oobr_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_COREINFO)
        assert(shiba_wlan_coreinfo_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EROM1)
        assert(shiba_wlan_erom1_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EROM2)
        assert(shiba_wlan_erom2_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_EROM2_CORES)
        assert(shiba_wlan_erom2_cores_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_OOBR_CORES)
        assert(shiba_wlan_oobr_cores_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_BARS)
        assert(shiba_wlan_bars_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ASSIGN)
        assert(shiba_wlan_assign_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_LAYOUT)
        assert(shiba_wlan_layout_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_DECODE)
        assert(shiba_wlan_decode_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_WINDOWS)
        assert(shiba_wlan_windows_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ATU_STAGE)
        assert(shiba_wlan_atu_stage_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_ATU_TOGGLE)
        assert(shiba_wlan_atu_toggle_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_BRIDGE_MEM)
        assert(shiba_wlan_bridge_mem_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_BRIDGE_SIZE)
        assert(shiba_wlan_bridge_size_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_BRIDGE_SERR)
        assert(shiba_wlan_bridge_serr_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_BRIDGE_RRS)
        assert(shiba_wlan_bridge_rrs_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_BRIDGE_INTX)
        assert(shiba_wlan_bridge_intx_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_POWERED_SEQUENCE)
        assert(shiba_wlan_powered_sequence_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_INPUT)
        assert(shiba_wlan_input_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_JOINT)
        assert(shiba_wlan_joint_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_LEVEL)
        assert(shiba_wlan_level_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PHY_STATE)
        assert(shiba_wlan_state_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PLL)
        assert(shiba_wlan_pll_set(NULL, 1) == RESULT);
    else if (ACTION == SHIBA_WLAN_PHY)
        assert(shiba_wlan_phy_set(NULL, 1) == RESULT);
    else
        assert(shiba_wlan_perst_set(NULL, 1) == RESULT);
    assert(shiba_wlan_phy_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_pll_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_state_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_level_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_joint_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_input_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_gate_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_source_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_reset_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_down_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_cal_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_l2_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_exit_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_gating_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_cap_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_eq_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_cal_eq_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_eq_cycle_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_hold_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_sequence_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_power_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_clkreq_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_powered_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_powered_reset_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_powered_cal_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_powered_sequence_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_retain_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_release_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_mode_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_linkdown_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_pending_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_qch_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_mnak_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_root_port_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_port_cal_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_port_timing_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_link_state_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_bridge_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_train_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_route_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_id_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_header_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_inventory_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_caps_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_rom_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_rom_size_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_extcfg_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_extcaps_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_pcie_ctl_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_rcb_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_ep_intx_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_common_clock_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_retrain_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_l1ss_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_pci_read_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_pci_vc_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_root_setup_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_root_scan_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_ep_scan_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_live_scan_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_claim_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_match_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_owned_layout_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_owned_decode_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_owned_chipid_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_live_config_set(NULL, 1) == -EALREADY);
    assert(scans == ((ACTION == SHIBA_WLAN_ROOT_SCAN || ACTION == SHIBA_WLAN_EP_SCAN) && !RESULT));
    assert(shiba_wlan_pci_ext_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_pme_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_selector_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_page_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_chipid_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_erom_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_oobr_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_coreinfo_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_erom1_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_erom2_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_erom2_cores_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_oobr_cores_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_bars_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_assign_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_layout_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_decode_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_windows_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_atu_stage_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_atu_toggle_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_bridge_mem_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_bridge_size_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_bridge_serr_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_bridge_rrs_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_bridge_intx_set(NULL, 1) == -EALREADY);
    assert(shiba_wlan_perst_set(NULL, 1) == -EALREADY);
    assert(!rescan && calls == 1);
    int reports = ACTION == SHIBA_WLAN_LIVE_CONFIG ? 7 :
                  ACTION == SHIBA_WLAN_OWNED_CHIPID ? 6 :
                  ACTION == SHIBA_WLAN_OWNED_DECODE ? 5 :
                  ACTION == SHIBA_WLAN_OWNED_LAYOUT ? 4 :
                  ACTION == SHIBA_WLAN_MATCH ? 3 :
                  ACTION == SHIBA_WLAN_CLAIM ? 2 : ACTION == SHIBA_WLAN_LIVE_SCAN;
    assert(successes == (RESULT == 0) * (1 + (missing ? 0 : reports)));
    assert(errors == (ACTION != SHIBA_WLAN_PERST && RESULT != 0));
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "trigger"
    for result, selected in (("0", "SHIBA_WLAN_PERST"), ("-EBUSY", "SHIBA_WLAN_PERST"),
                             ("0", "SHIBA_WLAN_PHY"), ("-EBUSY", "SHIBA_WLAN_PHY"),
                             ("0", "SHIBA_WLAN_PLL"), ("-EBUSY", "SHIBA_WLAN_PLL"),
                             ("0", "SHIBA_WLAN_PHY_STATE"), ("-EIO", "SHIBA_WLAN_PHY_STATE"),
                             ("0", "SHIBA_WLAN_LEVEL"), ("-EIO", "SHIBA_WLAN_LEVEL"),
                             ("0", "SHIBA_WLAN_JOINT"), ("-EIO", "SHIBA_WLAN_JOINT"),
                             ("0", "SHIBA_WLAN_INPUT"), ("-EIO", "SHIBA_WLAN_INPUT"),
                             ("0", "SHIBA_WLAN_GATE"), ("-EIO", "SHIBA_WLAN_GATE"),
                             ("0", "SHIBA_WLAN_SOURCE"), ("-EIO", "SHIBA_WLAN_SOURCE"),
                             ("0", "SHIBA_WLAN_RESET"), ("-EIO", "SHIBA_WLAN_RESET"),
                             ("0", "SHIBA_WLAN_DOWN"), ("-EIO", "SHIBA_WLAN_DOWN"),
                             ("0", "SHIBA_WLAN_CAL"), ("-EIO", "SHIBA_WLAN_CAL"),
                             ("0", "SHIBA_WLAN_L2"), ("-EIO", "SHIBA_WLAN_L2"),
                             ("0", "SHIBA_WLAN_EXIT"), ("-EIO", "SHIBA_WLAN_EXIT"),
                             ("0", "SHIBA_WLAN_GATING"), ("-EIO", "SHIBA_WLAN_GATING"),
                             ("0", "SHIBA_WLAN_DBI_CAP"), ("-EIO", "SHIBA_WLAN_DBI_CAP"),
                             ("0", "SHIBA_WLAN_DBI_EQ"), ("-EIO", "SHIBA_WLAN_DBI_EQ"),
                             ("0", "SHIBA_WLAN_CAL_EQ"), ("-EIO", "SHIBA_WLAN_CAL_EQ"),
                             ("0", "SHIBA_WLAN_L2_HOLD"), ("-EIO", "SHIBA_WLAN_L2_HOLD"),
                             ("0", "SHIBA_WLAN_SEQUENCE"), ("-EIO", "SHIBA_WLAN_SEQUENCE"),
                             ("0", "SHIBA_WLAN_POWER"), ("-EIO", "SHIBA_WLAN_POWER"),
                             ("0", "SHIBA_WLAN_CLKREQ"), ("-EIO", "SHIBA_WLAN_CLKREQ"),
                             ("0", "SHIBA_WLAN_POWERED_SOURCE"), ("-EIO", "SHIBA_WLAN_POWERED_SOURCE"),
                             ("0", "SHIBA_WLAN_POWERED_RESET"), ("-EIO", "SHIBA_WLAN_POWERED_RESET"),
                             ("0", "SHIBA_WLAN_POWERED_CAL"), ("-EIO", "SHIBA_WLAN_POWERED_CAL"),
                             ("0", "SHIBA_WLAN_RETAIN"), ("-EIO", "SHIBA_WLAN_RETAIN"),
                             ("0", "SHIBA_WLAN_RELEASE"), ("-EIO", "SHIBA_WLAN_RELEASE"),
                             ("0", "SHIBA_WLAN_MODE"), ("-EIO", "SHIBA_WLAN_MODE"),
                             ("0", "SHIBA_WLAN_LINKDOWN"), ("-EIO", "SHIBA_WLAN_LINKDOWN"),
                             ("0", "SHIBA_WLAN_PENDING"), ("-EIO", "SHIBA_WLAN_PENDING"),
                             ("0", "SHIBA_WLAN_QCH"), ("-EIO", "SHIBA_WLAN_QCH"),
                             ("0", "SHIBA_WLAN_MNAK"), ("-EIO", "SHIBA_WLAN_MNAK"),
                             ("0", "SHIBA_WLAN_ROOT_PORT"), ("-EIO", "SHIBA_WLAN_ROOT_PORT"),
                             ("0", "SHIBA_WLAN_PORT_CAL"), ("-EIO", "SHIBA_WLAN_PORT_CAL"),
                             ("0", "SHIBA_WLAN_PORT_TIMING"), ("-EIO", "SHIBA_WLAN_PORT_TIMING"),
                             ("0", "SHIBA_WLAN_LINK_STATE"), ("-EIO", "SHIBA_WLAN_LINK_STATE"),
                             ("0", "SHIBA_WLAN_BRIDGE"), ("-EIO", "SHIBA_WLAN_BRIDGE"),
                             ("0", "SHIBA_WLAN_TRAIN"), ("-EIO", "SHIBA_WLAN_TRAIN"),
                             ("0", "SHIBA_WLAN_ROUTE"), ("-EIO", "SHIBA_WLAN_ROUTE"),
                             ("0", "SHIBA_WLAN_ID"), ("-EIO", "SHIBA_WLAN_ID"),
                             ("0", "SHIBA_WLAN_HEADER"), ("-EIO", "SHIBA_WLAN_HEADER"),
                             ("0", "SHIBA_WLAN_INVENTORY"), ("-EIO", "SHIBA_WLAN_INVENTORY"),
                             ("0", "SHIBA_WLAN_CAPS"), ("-EIO", "SHIBA_WLAN_CAPS"),
                             ("0", "SHIBA_WLAN_ROM"), ("-EIO", "SHIBA_WLAN_ROM"),
                             ("0", "SHIBA_WLAN_ROM_SIZE"), ("-EIO", "SHIBA_WLAN_ROM_SIZE"),
                             ("0", "SHIBA_WLAN_EXTCFG"), ("-EIO", "SHIBA_WLAN_EXTCFG"),
                             ("0", "SHIBA_WLAN_EXTCAPS"), ("-EIO", "SHIBA_WLAN_EXTCAPS"),
                             ("0", "SHIBA_WLAN_PCIE_CTL"), ("-EIO", "SHIBA_WLAN_PCIE_CTL"),
                             ("0", "SHIBA_WLAN_RCB"), ("-EIO", "SHIBA_WLAN_RCB"),
                             ("0", "SHIBA_WLAN_EP_INTX"), ("-EIO", "SHIBA_WLAN_EP_INTX"),
                             ("0", "SHIBA_WLAN_COMMON_CLOCK"), ("-EIO", "SHIBA_WLAN_COMMON_CLOCK"),
                             ("0", "SHIBA_WLAN_RETRAIN"), ("-EIO", "SHIBA_WLAN_RETRAIN"),
                             ("0", "SHIBA_WLAN_L1SS"), ("-EIO", "SHIBA_WLAN_L1SS"),
                             ("0", "SHIBA_WLAN_PCI_READ"), ("-EIO", "SHIBA_WLAN_PCI_READ"),
                             ("0", "SHIBA_WLAN_PCI_VC"), ("-EIO", "SHIBA_WLAN_PCI_VC"),
                             ("0", "SHIBA_WLAN_ROOT_SETUP"), ("-EIO", "SHIBA_WLAN_ROOT_SETUP"),
                             ("0", "SHIBA_WLAN_ROOT_SCAN"), ("-EIO", "SHIBA_WLAN_ROOT_SCAN"),
                             ("0", "SHIBA_WLAN_EP_SCAN"), ("-EIO", "SHIBA_WLAN_EP_SCAN"),
                             ("0", "SHIBA_WLAN_LIVE_SCAN"), ("-EIO", "SHIBA_WLAN_LIVE_SCAN"),
                             ("0", "SHIBA_WLAN_CLAIM"), ("-EIO", "SHIBA_WLAN_CLAIM"),
                             ("0", "SHIBA_WLAN_MATCH"), ("-EIO", "SHIBA_WLAN_MATCH"),
                             ("0", "SHIBA_WLAN_OWNED_DECODE"), ("-EIO", "SHIBA_WLAN_OWNED_DECODE"),
                             ("0", "SHIBA_WLAN_OWNED_CHIPID"), ("-EIO", "SHIBA_WLAN_OWNED_CHIPID"),
                             ("0", "SHIBA_WLAN_LIVE_CONFIG"), ("-EIO", "SHIBA_WLAN_LIVE_CONFIG"),
                             ("0", "SHIBA_WLAN_OWNED_LAYOUT"), ("-EIO", "SHIBA_WLAN_OWNED_LAYOUT"),
                             ("0", "SHIBA_WLAN_PCI_EXT"), ("-EIO", "SHIBA_WLAN_PCI_EXT"),
                             ("0", "SHIBA_WLAN_PME"), ("-EIO", "SHIBA_WLAN_PME"),
                             ("0", "SHIBA_WLAN_SELECTOR"), ("-EIO", "SHIBA_WLAN_SELECTOR"),
                             ("0", "SHIBA_WLAN_PAGE"), ("-EIO", "SHIBA_WLAN_PAGE"),
                             ("0", "SHIBA_WLAN_CHIPID"), ("-EIO", "SHIBA_WLAN_CHIPID"),
                             ("0", "SHIBA_WLAN_EROM"), ("-EIO", "SHIBA_WLAN_EROM"),
                             ("0", "SHIBA_WLAN_OOBR"), ("-EIO", "SHIBA_WLAN_OOBR"),
                             ("0", "SHIBA_WLAN_COREINFO"), ("-EIO", "SHIBA_WLAN_COREINFO"),
                             ("0", "SHIBA_WLAN_EROM1"), ("-EIO", "SHIBA_WLAN_EROM1"),
                             ("0", "SHIBA_WLAN_EROM2"), ("-EIO", "SHIBA_WLAN_EROM2"),
                             ("0", "SHIBA_WLAN_EROM2_CORES"), ("-EIO", "SHIBA_WLAN_EROM2_CORES"),
                             ("0", "SHIBA_WLAN_OOBR_CORES"), ("-EIO", "SHIBA_WLAN_OOBR_CORES"),
                             ("0", "SHIBA_WLAN_BARS"), ("-EIO", "SHIBA_WLAN_BARS"),
                             ("0", "SHIBA_WLAN_ASSIGN"), ("-EIO", "SHIBA_WLAN_ASSIGN"),
                             ("0", "SHIBA_WLAN_LAYOUT"), ("-EIO", "SHIBA_WLAN_LAYOUT"),
                             ("0", "SHIBA_WLAN_DECODE"), ("-EIO", "SHIBA_WLAN_DECODE"),
                             ("0", "SHIBA_WLAN_WINDOWS"), ("-EIO", "SHIBA_WLAN_WINDOWS"),
                             ("0", "SHIBA_WLAN_ATU_STAGE"), ("-EIO", "SHIBA_WLAN_ATU_STAGE"),
                             ("0", "SHIBA_WLAN_ATU_TOGGLE"), ("-EIO", "SHIBA_WLAN_ATU_TOGGLE"),
                             ("0", "SHIBA_WLAN_BRIDGE_MEM"), ("-EIO", "SHIBA_WLAN_BRIDGE_MEM"),
                             ("0", "SHIBA_WLAN_BRIDGE_SIZE"), ("-EIO", "SHIBA_WLAN_BRIDGE_SIZE"),
                             ("0", "SHIBA_WLAN_BRIDGE_SERR"), ("-EIO", "SHIBA_WLAN_BRIDGE_SERR"),
                             ("0", "SHIBA_WLAN_BRIDGE_RRS"), ("-EIO", "SHIBA_WLAN_BRIDGE_RRS"),
                             ("0", "SHIBA_WLAN_BRIDGE_INTX"), ("-EIO", "SHIBA_WLAN_BRIDGE_INTX"),
                             ("0", "SHIBA_WLAN_POWERED_SEQUENCE"), ("-EIO", "SHIBA_WLAN_POWERED_SEQUENCE"),
                             ("0", "SHIBA_WLAN_EQ_CYCLE"), ("-EIO", "SHIBA_WLAN_EQ_CYCLE")):
        subprocess.run(["cc", "-Wall", "-Werror", "-O2", "-x", "c", "-", "-o", exe,
                        f"-DRESULT={result}", f"-DACTION={selected}"],
                       input=types + action + once + setter + phy_setter + pll_setter +
                       state_setter + level_setter + joint_setter + input_setter +
                       gate_setter + source_setter + reset_setter + down_setter + cal_setter +
                       l2_setter + exit_setter + gating_setter + cap_setter + eq_setter + cal_eq_setter +
                       eq_cycle_setter + hold_setter + sequence_setter + power_setter +
                       clkreq_setter + powered_setter + powered_reset_setter + powered_cal_setter +
                       powered_sequence_setter + retain_setter + release_setter + mode_setter +
                       linkdown_setter + pending_setter + qch_setter + mnak_setter + port_setter +
                       cal_port_setter + timing_port_setter + link_state_setter + bridge_setter + train_setter +
                       route_setter + id_setter + header_setter + inventory_setter + caps_setter + rom_setter + rom_size_setter + extcfg_setter + extcaps_setter + pcie_ctl_setter + rcb_setter + ep_intx_setter + common_clock_setter + retrain_setter + l1ss_setter + pci_read_setter + pci_ext_setter + pci_vc_setter + root_setup_setter + root_scan_setter + ep_scan_setter + live_scan_setter + pme_setter + selector_setter + page_setter + chipid_setter + erom_setter + oobr_setter + coreinfo_setter + erom1_setter + erom2_setter + erom2_cores_setter + oobr_cores_setter + bars_setter + assign_setter + layout_setter + decode_setter + windows_setter + atu_stage_setter + atu_toggle_setter + bridge_mem_setter + bridge_size_setter + bridge_serr_setter + bridge_rrs_setter + bridge_intx_setter + trigger,
                       text=True, check=True)
        subprocess.run([exe], check=True)
        if selected in ("SHIBA_WLAN_LIVE_SCAN", "SHIBA_WLAN_CLAIM", "SHIBA_WLAN_MATCH",
                        "SHIBA_WLAN_OWNED_LAYOUT", "SHIBA_WLAN_OWNED_DECODE",
                        "SHIBA_WLAN_OWNED_CHIPID",
                        "SHIBA_WLAN_LIVE_CONFIG") and result == "0":
            # A completed power cycle alone cannot certify PCI removal.
            for missing in ("root", "endpoint"):
                subprocess.run([exe, missing], check=True)
controls = re.findall(r'debugfs_create_file\("shiba-wlan-[\w-]+", 0200, NULL, NULL,\s+&shiba_wlan_(\w+)_fops', source)
refused = re.findall(r'shiba_wlan_(\w+)_set\(NULL, 1\) == -EALREADY', trigger)
assert controls and sorted(controls) == sorted(refused)
print(f"All {len(controls)} WLAN triggers share one request even after an error.")
