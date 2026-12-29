#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the RAM Hibern8 host and WLUN callbacks with and without device sleep."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("linux", type=Path)
profiles = parser.add_mutually_exclusive_group()
profiles.add_argument("--hibern8", action="store_true")
profiles.add_argument("--device-sleep", action="store_true")
args = parser.parse_args()
core = args.linux / "drivers/ufs/core"
source = (core / "ufshcd.c").read_text()


def function(name, text=source):
    match = re.search(r"^(?:static )?(?:int|irqreturn_t|ssize_t|void|enum scsi_timeout_action) "
                      + name + r"\([^;]*?\n\{.*?\n\}",
                      text, re.M | re.S)
    assert match, name
    return match[0]


def hooks(name, config="HIBERN8"):
    return re.findall(rf"^#ifdef CONFIG_SHIBA_RAM_UFS_{config}\n(.*?)^#endif",
                      function(name), re.M | re.S)


callbacks = [function("shiba_ufs_retained")]
completion = ssu_timeout = ""
if not args.hibern8:
    completion, = hooks("ufshcd_compl_one_cqe", "DEVICE_SLEEP")
    ssu_timeout, = hooks("ufshcd_eh_timed_out", "DEVICE_SLEEP")
    callbacks.extend(["#ifdef CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP",
                      function("shiba_ufs_device_power"), "#endif"])
callbacks.extend(function(name) for name in (
    "shiba_h8_exit", "shiba_h8_suspend", "shiba_h8_resume",
    "ufshcd_wl_suspend", "ufshcd_wl_resume", "ufshcd_system_suspend", "ufshcd_system_resume"))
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
typedef uint8_t u8;
#define U32_MAX UINT32_MAX
#define CONFIG_SHIBA_RAM_UFS_HIBERN8 1
#define CONFIG_SHIBA_RAM_UFS_TEST 1
#define IS_ENABLED(x) defined_##x
#define defined_CONFIG_SHIBA_RAM_UFS_TEST 1
#define defined_CONFIG_SHIBA_WLAN_FREEZER_TEST 0
#define defined_CONFIG_SHIBA_UFS_FREEZER_TEST 0
#ifdef CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP
#define defined_CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP 1
#else
#define defined_CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP 0
#endif
#define DEVICE_SLEEP IS_ENABLED(CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP)
#define WRITE_ONCE(x, v) ((x) = (v))
#define scoped_guard(...) if (true)
#define spin_trylock(lock) (*(lock) ? false : (*(lock) = true))
#define spin_unlock(lock) up(lock)
#define shiba_ram_s2idle_active() true
#define shiba_ufs_data_guard_active() true
#define shiba_ufs_controller_matches(dev) true
#define pm_runtime_suspended(dev) false
#define ufshcd_is_link_active(h) (!(h)->asleep)
#define ufshcd_is_link_hibern8(h) ((h)->asleep)
#define ufshcd_is_ufs_dev_active(h) ((h)->curr_dev_pwr_mode == UFS_ACTIVE_PWR_MODE)
#define ufshcd_is_ufs_dev_sleep(h) ((h)->curr_dev_pwr_mode == UFS_SLEEP_PWR_MODE)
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
#define __ufshcd_wl_suspend(...) (assert(false), -EINVAL)
#define __ufshcd_wl_resume(...) (assert(false), -EINVAL)
#define to_scsi_device(d) (&(d)->lun)
#define shost_priv(host) (host)
#define flush_work(work) assert(hba->host_sem)
#define dev_err(...) ((void)0)
#define pr_err(...) ((void)0)
static void down(bool *held) { assert(!*held); *held = true; }
static void up(bool *held) { assert(*held); *held = false; }
typedef int ktime_t;
#define ktime_get() 0
#define trace_ufshcd_wl_suspend(...) ((void)start)
#define trace_ufshcd_wl_resume(...) ((void)start)
#define trace_ufshcd_system_suspend(...) ((void)start)
#define trace_ufshcd_system_resume(...) ((void)start)
static bool trace = true;
#define pr_info(...) do { if (trace) printf(__VA_ARGS__); } while (0)

enum { UFS_EVT_HOST_RESET, UFSHCD_STATE_OPERATIONAL, UIC_LINK_HIBERN8_STATE,
       UIC_CMD_DME_HIBER_ENTER, UIC_CMD_DME_HIBER_EXIT,
       UIC_POWER_MODE = 0x10, UIC_HIBERNATE_EXIT = 0x20, UIC_HIBERNATE_ENTER = 0x40,
       UFSHCD_UIC_HIBERN8_MASK = 0x60, UFSHCD_UIC_PWR_MASK = 0x70 };
enum ufs_dev_pwr_mode { UFS_ACTIVE_PWR_MODE = 1, UFS_SLEEP_PWR_MODE, UFS_POWERDOWN_PWR_MODE };
struct ufs_hba {
    struct { u32 irq; int cycles, device_cycles; u8 ssu; } shiba_h8;
    struct { u32 hibern8_exit_cnt; struct { int cnt; } event[1]; } ufs_stats;
    bool is_powered, is_sys_suspended, is_irq_enabled, pm_op_in_progress;
    struct scsi_device *ufs_device_wlun;
    struct { bool b_rpm_dev_flush_capable; } dev_info;
    enum ufs_dev_pwr_mode curr_dev_pwr_mode;
    bool host_sem, auto_bkops_enabled, outstanding_lock;
    bool asleep, automatic, gating, scaling;
    int ufshcd_state, outstanding_reqs, mask;
};
struct scsi_device { struct ufs_hba *host; };
struct device { struct ufs_hba *hba; struct scsi_device lun; };
struct uic_command { int command; };
enum fault { OK, FAILED, STATUS, TIMEOUT, LATE, WRONG, MIXED, DUPLICATE, MISCOUNT,
             NO_PROOF, OCS, TRANSACTION, LUN, TAG, RESPONSE, SCSI_STATUS, RESULT, OPCODE, OWNER, NO_PM };
static enum fault entry, exit_fault;
static int enters, exits, sleeps, wakes;

#ifdef CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP
enum { START_STOP = 0x1b, UFS_UPIU_UFS_DEVICE_WLUN = 0xd0, UPIU_TRANSACTION_RESPONSE = 0x21,
       OCS_SUCCESS = 0 };
struct utp_upiu_header { u8 transaction_code, lun, task_tag, response, status; };
struct utp_upiu_rsp { struct utp_upiu_header header; };
struct ufshcd_lrb { struct utp_upiu_rsp *ucd_rsp_ptr; };
struct scsi_cmnd { struct scsi_device *device; u8 cmnd[6]; int result; };
#define ufshcd_get_tr_ocs(lrb, cqe) (fault == OCS)
static void complete_ssu(struct ufs_hba *hba, u8 value, enum fault fault)
{
    int task_tag = 7;
    struct scsi_cmnd command = {
        .device = fault == OWNER ? NULL : hba->ufs_device_wlun,
        .cmnd = {fault == OPCODE ? 0 : START_STOP, [4] = value}, .result = fault == RESULT,
    }, *cmd = &command;
    struct utp_upiu_rsp rsp = { .header = {
        .transaction_code = fault == TRANSACTION ? 0 : UPIU_TRANSACTION_RESPONSE,
        .lun = fault == LUN ? 0 : UFS_UPIU_UFS_DEVICE_WLUN,
        .task_tag = fault == TAG ? 0 : task_tag, .response = fault == RESPONSE,
        .status = fault == SCSI_STATUS,
    }};
    struct ufshcd_lrb lrb = { &rsp }, *lrbp = &lrb;
    if (fault == NO_PM) hba->pm_op_in_progress = false;
    if (fault == TIMEOUT) {
""" + ssu_timeout + r"""
    }
""" + completion + r"""
    if (fault == NO_PM) hba->pm_op_in_progress = true;
}

static int recoveries;
static void ufshcd_force_error_recovery(struct ufs_hba *hba)
{
    assert(hba->host_sem && !hba->pm_op_in_progress);
    recoveries++;
}
static enum fault sleep_fault, active_fault;
static int ufshcd_set_dev_pwr_mode(struct ufs_hba *hba, enum ufs_dev_pwr_mode mode)
{
    bool sleep = mode == UFS_SLEEP_PWR_MODE;
    enum fault fault = sleep ? sleep_fault : active_fault;
    assert(hba->host_sem && hba->pm_op_in_progress && !hba->asleep);
    assert(!hba->dev_info.b_rpm_dev_flush_capable && !hba->auto_bkops_enabled);
    assert(sleep ? ufshcd_is_ufs_dev_active(hba) :
           (mode == UFS_ACTIVE_PWR_MODE && ufshcd_is_ufs_dev_sleep(hba)));
    if (sleep) ++sleeps;
    else ++wakes;
    if (fault == FAILED) return -ENODEV;
    if (fault != MISCOUNT) hba->curr_dev_pwr_mode = mode;
    if (fault != NO_PROOF) complete_ssu(hba, mode << 4, fault);
    return 0;
}
#endif

static void indicate(struct ufs_hba *hba, struct uic_command *cmd, u32 intr_status)
{
""" + irq + r"""
}

static int command(struct ufs_hba *hba, bool enter)
{
    struct uic_command cmd = {enter ? UIC_CMD_DME_HIBER_ENTER : UIC_CMD_DME_HIBER_EXIT};
    enum fault fault = enter ? entry : exit_fault;
    u32 bit = enter ? UIC_HIBERNATE_ENTER : UIC_HIBERNATE_EXIT;
    assert(hba->asleep != enter && hba->host_sem && !hba->pm_op_in_progress);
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
    struct ufs_hba h;
    struct device dev = { &h, { &h } };
    const struct ufs_hba awake = {
        .is_powered = true, .is_irq_enabled = true, .curr_dev_pwr_mode = UFS_ACTIVE_PWR_MODE,
        .ufs_device_wlun = &dev.lun, .ufshcd_state = UFSHCD_STATE_OPERATIONAL,
        .mask = UFSHCD_UIC_PWR_MASK,
    };
    struct ufs_hba ready = awake;
    h = awake;
    char buf[16];
#define CYCLES() shiba_h8_cycles_show(&dev, NULL, buf)
    assert(CYCLES() == 2 && !strcmp(buf, "0\n"));
#define REJECT(change) do { h = awake; change; \
    assert(CYCLES() == -EIO); } while (0)
    REJECT(h.asleep = true);
    REJECT(h.is_sys_suspended = true);
    REJECT(h.ufs_stats.event[UFS_EVT_HOST_RESET].cnt++);
    REJECT(h.ufs_stats.hibern8_exit_cnt++);
    REJECT(h.shiba_h8.cycles = -EIO);
    if (DEVICE_SLEEP) {
        REJECT(h.curr_dev_pwr_mode = UFS_SLEEP_PWR_MODE);
        REJECT(h.shiba_h8.device_cycles++);
        REJECT(h.ufs_stats.hibern8_exit_cnt = h.shiba_h8.cycles = 1);
    }
    h = awake;
    for (int i = 1; i <= 5; i++) {
        assert(!ufshcd_wl_suspend(&dev) && h.host_sem && h.is_sys_suspended);
        assert(!h.pm_op_in_progress && sleeps == i * DEVICE_SLEEP && CYCLES() == -EIO);
        assert(!ufshcd_system_suspend(&dev) && h.asleep && h.shiba_h8.cycles == i - 1);
        assert(!ufshcd_system_resume(&dev) && !h.asleep && h.shiba_h8.cycles == i);
        assert(enters == i && exits == i && h.ufs_stats.hibern8_exit_cnt == (u32)i);
        assert(h.host_sem && CYCLES() == -EIO);
        assert(!ufshcd_wl_resume(&dev) && !h.host_sem && !h.is_sys_suspended);
        assert(!h.pm_op_in_progress && wakes == i * DEVICE_SLEEP && ufshcd_is_ufs_dev_active(&h));
        assert(h.shiba_h8.device_cycles == wakes);
        assert(CYCLES() == 2 && buf[0] == '0' + i && !strcmp(buf + 1, "\n"));
    }
    trace = false;
    if (DEVICE_SLEEP) {
        assert(ufshcd_wl_suspend(&dev) == -EBUSY && sleeps == 5 && !h.host_sem);
    } else {
        assert(!ufshcd_wl_suspend(&dev));
        assert(ufshcd_system_suspend(&dev) == -EBUSY);
        assert(!ufshcd_wl_resume(&dev) && !h.host_sem);
    }
    assert(h.shiba_h8.cycles == -EIO && enters == 5 && exits == 5);

    /* Inject host faults after the WLUN has successfully suspended. */
    ready.host_sem = ready.is_sys_suspended = true;
    if (DEVICE_SLEEP) ready.curr_dev_pwr_mode = UFS_SLEEP_PWR_MODE;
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
    REFUSE(h.curr_dev_pwr_mode = UFS_POWERDOWN_PWR_MODE);
    REFUSE(h.asleep = true);
    REFUSE(h.outstanding_reqs = 1);
    assert(!h.outstanding_lock);
#ifdef CHECK_BITMAP_LOCK
    REFUSE(h.outstanding_lock = true);
    assert(h.outstanding_lock);
#endif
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
    INVALIDATE(h.curr_dev_pwr_mode = UFS_POWERDOWN_PWR_MODE);
    INVALIDATE(exit_fault = MISCOUNT);

#ifdef CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP
    /* A failed WLUN suspend gets no resume, so it must release host_sem itself. */
    entry = exit_fault = OK;
    sleeps = wakes = 0;
#define BLOCK(change) do { h = awake; change; \
    assert(ufshcd_wl_suspend(&dev) == -EBUSY && !h.host_sem && CYCLES() == -EIO); } while (0)
    BLOCK(h.auto_bkops_enabled = true);
    BLOCK(h.dev_info.b_rpm_dev_flush_capable = true);
    BLOCK(h.is_irq_enabled = false);
    BLOCK(h.pm_op_in_progress = true);
    BLOCK(h.shiba_h8.device_cycles++);
    BLOCK(h.ufs_stats.event[UFS_EVT_HOST_RESET].cnt++);
    assert(!sleeps && !wakes && !recoveries);
    h = awake; sleep_fault = FAILED;
    assert(ufshcd_wl_suspend(&dev) == -ENODEV && !h.host_sem && !h.pm_op_in_progress);
    assert(sleeps == 1 && !wakes && recoveries == 1 && CYCLES() == -EIO);

    /* A failed host suspend still gets a WLUN resume. Recover only on a usable link. */
    sleep_fault = OK;
    for (int broken = 0; broken < 2; broken++) {
        h = awake; wakes = enters = 0;
        entry = WRONG; exit_fault = broken ? FAILED : OK;
        assert(!ufshcd_wl_suspend(&dev) && h.host_sem);
        assert(ufshcd_system_suspend(&dev) < 0 && enters == 1);
        assert(ufshcd_wl_resume(&dev) < 0 && !h.host_sem && !h.pm_op_in_progress);
        assert(wakes == !broken && !h.shiba_h8.device_cycles && CYCLES() == -EIO);
    }
    /* A late completion, stale proof or malformed UPIU cannot validate either SSU. */
    entry = exit_fault = OK;
    enum fault faults[] = { FAILED, MISCOUNT, TIMEOUT, NO_PROOF, OCS, TRANSACTION, LUN,
                            TAG, RESPONSE, SCSI_STATUS, RESULT, OPCODE, OWNER, NO_PM };
    for (unsigned i = 0; i < sizeof(faults) / sizeof(faults[0]); i++) {
        if (faults[i] != FAILED) {
            h = awake; wakes = enters = 0;
            h.shiba_h8.ssu = 0x20;
            sleep_fault = faults[i]; active_fault = OK;
            assert(!ufshcd_wl_suspend(&dev) && h.host_sem && h.shiba_h8.cycles == -EIO);
            assert(ufshcd_system_suspend(&dev) < 0 && !enters);
            assert(ufshcd_wl_resume(&dev) < 0 && !h.host_sem && !h.pm_op_in_progress);
            assert(wakes == (faults[i] != MISCOUNT) && !h.shiba_h8.device_cycles && CYCLES() == -EIO);
        }
        sleep_fault = OK;
        h = awake; active_fault = faults[i];
        assert(!ufshcd_wl_suspend(&dev) && !ufshcd_system_suspend(&dev));
        assert(!ufshcd_system_resume(&dev));
        h.shiba_h8.ssu = 0x10;
        assert(ufshcd_wl_resume(&dev) < 0 && !h.host_sem && !h.pm_op_in_progress);
        assert(h.shiba_h8.cycles == -EIO && !h.shiba_h8.device_cycles && CYCLES() == -EIO);
    }
    assert(recoveries == 2);
#endif
}
"""


def check(device_sleep):
    config = "#define CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP 1" if device_sleep else ""
    # Earlier standalone RAM test kernels predate the bitmap lock check.
    if "spin_trylock(&hba->outstanding_lock)" in callbacks[0]:
        config += "\n#define CHECK_BITMAP_LOCK 1"
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "test"
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                        "-fsanitize=undefined", "-fno-sanitize-recover=all", "-x", "c", "-", "-o", exe],
                       input="\n".join([config, model, *callbacks, test]), text=True, check=True)
        run = subprocess.run([exe], text=True, stdout=subprocess.PIPE, timeout=5, check=True)
    expected = []
    mode = "sleep" if device_sleep else "active"
    for cycle in range(1, 6):
        expected.append("shiba-ram-ufs: device suspend active and idle")
        if device_sleep:
            expected.append(f"shiba-ram-ufs: device sleep cycle={cycle} ssu=0x20")
        expected.extend([f"shiba-ram-ufs: host suspend {mode} and idle",
                         f"shiba-ram-h8: enter cycle={cycle} irq=0x40",
                         f"shiba-ram-h8: exit cycle={cycle} irq=0x20",
                         f"shiba-ram-ufs: host resume {mode} and idle"])
        if device_sleep:
            expected.append(f"shiba-ram-ufs: device active cycle={cycle} ssu=0x10")
        expected.append("shiba-ram-ufs: device resume active and idle")
    assert run.stdout.splitlines() == expected, run.stdout
    print(f"Five Hibern8 pairs passed with device {mode}. Fault and recovery checks passed.")


if not args.device_sleep:
    check(False)
if not args.hibern8:
    check(True)
