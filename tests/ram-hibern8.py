#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the RAM Hibern8 callbacks against a synchronous UFS controller model."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile


core = Path(sys.argv[1]) / "drivers/ufs/core"
source = (core / "ufshcd.c").read_text()


def function(name, text=source):
    match = re.search(r"^(?:static )?(?:int|irqreturn_t|ssize_t) " + name + r"\([^;]*?\n\{.*?\n\}",
                      text, re.M | re.S)
    assert match, name
    return match[0]


def hooks(name):
    return re.findall(r"^#ifdef CONFIG_SHIBA_RAM_UFS_HIBERN8\n(.*?)^#endif",
                      function(name), re.M | re.S)


callbacks = [function(name) for name in (
    "shiba_ufs_retained", "shiba_h8_exit", "shiba_h8_suspend", "shiba_h8_resume",
    "ufshcd_system_suspend", "ufshcd_system_resume")]
callbacks.append(function("shiba_h8_cycles_show", (core / "ufs-sysfs.c").read_text()))
reset, timeout = hooks("ufshcd_uic_pwr_ctrl")
irq, = hooks("ufshcd_uic_cmd_compl")

model = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

struct device_attribute;
#define READ_ONCE(x) (x)
#define sysfs_emit(buf, fmt, value) snprintf(buf, 16, fmt, value)

typedef uint32_t u32;
#define U32_MAX UINT32_MAX
#define CONFIG_SHIBA_RAM_UFS_HIBERN8 1
#define CONFIG_SHIBA_RAM_UFS_TEST 1
#define IS_ENABLED(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define scoped_guard(...) if (true)
#define shiba_ram_s2idle_active() true
#define shiba_ufs_data_guard_active() true
#define shiba_ufs_controller_matches(dev) true
#define pm_runtime_suspended(dev) false
#define ufshcd_is_link_active(h) (!(h)->asleep)
#define ufshcd_is_link_hibern8(h) ((h)->asleep)
#define ufshcd_is_ufs_dev_active(h) (!(h)->standby)
#define ufshcd_is_ufs_dev_busy(h) false
#define ufshcd_eh_in_progress(h) false
#define ufshcd_is_auto_hibern8_enabled(h) ((h)->automatic)
#define ufshcd_is_clkgating_allowed(h) ((h)->gating)
#define ufshcd_is_clkscaling_supported(h) ((h)->scaling)
#define ufshcd_readl(h, reg) ((h)->mask)
#define ufshcd_set_link_active(h) ((h)->asleep = false)
#define dev_get_drvdata(d) ((d)->hba)
#define ufshcd_suspend(h) (assert(false), -EINVAL)
#define ufshcd_resume(h) (assert(false), -EINVAL)
typedef int ktime_t;
#define ktime_get() 0
#define trace_ufshcd_system_suspend(...) ((void)start)
#define trace_ufshcd_system_resume(...) ((void)start)
static bool trace = true;
#define pr_info(...) do { if (trace) printf(__VA_ARGS__); } while (0)

enum { UFS_EVT_HOST_RESET, UFSHCD_STATE_OPERATIONAL, UIC_LINK_HIBERN8_STATE,
       UIC_CMD_DME_HIBER_ENTER, UIC_CMD_DME_HIBER_EXIT,
       UIC_POWER_MODE = 0x10, UIC_HIBERNATE_EXIT = 0x20, UIC_HIBERNATE_ENTER = 0x40,
       UFSHCD_UIC_HIBERN8_MASK = 0x60, UFSHCD_UIC_PWR_MASK = 0x70 };
struct ufs_hba {
    struct { u32 irq; int cycles; } shiba_h8;
    struct { u32 hibern8_exit_cnt; struct { int cnt; } event[1]; } ufs_stats;
    bool is_powered, is_sys_suspended, is_irq_enabled, pm_op_in_progress, ufs_device_wlun;
    bool asleep, standby, automatic, gating, scaling;
    int ufshcd_state, outstanding_reqs, mask;
};
struct device { struct ufs_hba *hba; };
struct uic_command { int command; };
enum fault { OK, FAILED, STATUS, TIMEOUT, LATE, WRONG, MIXED, DUPLICATE, MISCOUNT };
static enum fault entry, exit_fault;
static int enters, exits;

static void indicate(struct ufs_hba *hba, struct uic_command *cmd, u32 intr_status)
{
""" + irq + r"""
}

static int command(struct ufs_hba *hba, bool enter)
{
    struct uic_command cmd = {enter ? UIC_CMD_DME_HIBER_ENTER : UIC_CMD_DME_HIBER_EXIT};
    enum fault fault = enter ? entry : exit_fault;
    u32 bit = enter ? UIC_HIBERNATE_ENTER : UIC_HIBERNATE_EXIT;
    assert(hba->asleep != enter);
    if (enter) ++enters;
    else ++exits;
""" + reset + r"""
    if (fault == FAILED) return -ENOLINK;
    if (fault == TIMEOUT || fault == LATE) {
""" + timeout + r"""
        if (fault == TIMEOUT) return -ETIMEDOUT;
    }
    if (fault == WRONG) bit = UIC_POWER_MODE;
    if (fault == MIXED) bit |= UIC_POWER_MODE;
    indicate(hba, &cmd, bit);
    if (fault == DUPLICATE) indicate(hba, &cmd, bit);
    if (fault == STATUS) return 2;
    if (enter) hba->asleep = true;
    else if (fault != MISCOUNT) hba->ufs_stats.hibern8_exit_cnt++;
    return 0;
}

static int ufshcd_link_state_transition(struct ufs_hba *hba, int state, bool bkops)
{
    assert(state == UIC_LINK_HIBERN8_STATE && !bkops);
    return command(hba, true);
}
#define ufshcd_uic_hibern8_exit(h) command(h, false)
"""

test = r"""
int main(void)
{
    const struct ufs_hba ready = {
        .is_powered = true, .is_sys_suspended = true, .is_irq_enabled = true,
        .ufs_device_wlun = true, .ufshcd_state = UFSHCD_STATE_OPERATIONAL,
        .mask = UFSHCD_UIC_PWR_MASK,
    };
    struct ufs_hba h = ready;
    struct device dev = { &h };
    char buf[16];
#define CYCLES() shiba_h8_cycles_show(&dev, NULL, buf)
    assert(CYCLES() == -EIO);
    h.is_sys_suspended = false;
    assert(CYCLES() == 2 && !strcmp(buf, "0\n"));
#define REJECT(change) do { h = ready; h.is_sys_suspended = false; change; \
    assert(CYCLES() == -EIO); } while (0)
    REJECT(h.asleep = true);
    REJECT(h.ufs_stats.event[UFS_EVT_HOST_RESET].cnt++);
    REJECT(h.ufs_stats.hibern8_exit_cnt++);
    REJECT(h.shiba_h8.cycles = -EIO);
    h = ready;
    for (int i = 1; i <= 5; i++) {
        assert(!ufshcd_system_suspend(&dev) && h.asleep && h.shiba_h8.cycles == i - 1);
        assert(!ufshcd_system_resume(&dev) && !h.asleep && h.shiba_h8.cycles == i);
        assert(enters == i && exits == i && h.ufs_stats.hibern8_exit_cnt == (u32)i);
        assert(CYCLES() == -EIO);
        h.is_sys_suspended = false;
        assert(CYCLES() == 2 && buf[0] == '0' + i && !strcmp(buf + 1, "\n"));
        h.is_sys_suspended = true;
    }
    trace = false;
    assert(ufshcd_system_suspend(&dev) == -EBUSY && enters == 5 && exits == 5);
    assert(h.shiba_h8.cycles == -EIO);

    for (enum fault f = FAILED; f <= DUPLICATE; f++) {
        int error = f == FAILED ? -ENOLINK : f == TIMEOUT ? -ETIMEDOUT : -EIO;
        h = ready; enters = exits = 0;
        entry = f; exit_fault = OK;
        assert(ufshcd_system_suspend(&dev) == error);
        assert(enters == 1 && exits == (f >= LATE) && !h.asleep && h.shiba_h8.cycles == -EIO);
        h = ready; enters = exits = 0;
        entry = OK; exit_fault = f;
        assert(!ufshcd_system_suspend(&dev) && ufshcd_system_resume(&dev) == error);
        assert(enters == 1 && exits == 1 && h.asleep == (f < LATE) && h.shiba_h8.cycles == -EIO);
    }
    h = ready; entry = WRONG; exit_fault = FAILED;
    assert(ufshcd_system_suspend(&dev) == -ENOLINK && h.asleep && h.shiba_h8.cycles == -EIO);
    entry = exit_fault = OK;
    enters = exits = 0;
#define REFUSE(change) do { h = ready; change; \
    assert(ufshcd_system_suspend(&dev) == -EBUSY && h.shiba_h8.cycles == -EIO); } while (0)
    REFUSE(h.is_powered = false);
    REFUSE(h.standby = true);
    REFUSE(h.asleep = true);
    REFUSE(h.outstanding_reqs = 1);
    REFUSE(h.pm_op_in_progress = true);
    REFUSE(h.automatic = true);
    REFUSE(h.scaling = true);
    REFUSE(h.gating = true);
    REFUSE(h.is_irq_enabled = false);
    REFUSE(h.mask &= ~UIC_HIBERNATE_ENTER);
    REFUSE(h.mask &= ~UIC_HIBERNATE_EXIT);
    REFUSE(h.ufs_stats.event[UFS_EVT_HOST_RESET].cnt++);
    REFUSE(h.ufs_stats.hibern8_exit_cnt++);
    h = ready;
    assert(ufshcd_system_resume(&dev) == -EIO && h.shiba_h8.cycles == -EIO);
    assert(!enters && !exits);
#define INVALIDATE(change) do { h = ready; assert(!ufshcd_system_suspend(&dev)); change; \
    assert(ufshcd_system_resume(&dev) < 0 && !h.asleep && h.shiba_h8.cycles == -EIO); } while (0)
    INVALIDATE(h.ufs_stats.event[UFS_EVT_HOST_RESET].cnt++);
    INVALIDATE(h.ufs_stats.hibern8_exit_cnt++);
    INVALIDATE(h.shiba_h8.cycles = -EIO);
    INVALIDATE(h.standby = true);
    INVALIDATE(exit_fault = MISCOUNT);
}
"""

with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "test"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-x", "c", "-", "-o", exe],
                   input="\n".join([model, *callbacks, test]), text=True, check=True)
    run = subprocess.run([exe], text=True, stdout=subprocess.PIPE, timeout=5, check=True)
    expected = []
    for cycle in range(1, 6):
        expected.extend(["shiba-ram-ufs: host suspend active and idle",
                         f"shiba-ram-h8: enter cycle={cycle} irq=0x40",
                         f"shiba-ram-h8: exit cycle={cycle} irq=0x20",
                         "shiba-ram-ufs: host resume active and idle"])
    assert run.stdout.splitlines() == expected, run.stdout

print("Five Hibern8 pairs passed. Invalid state, IRQ, timeout and recovery paths rejected.")
