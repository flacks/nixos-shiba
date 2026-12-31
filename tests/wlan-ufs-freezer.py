#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the Shiba UFS freezer checks with host-only queues, controller and clock."""

import argparse
import os
from pathlib import Path
import re
import resource
import shlex
import shutil
import subprocess
import tempfile


MODEL = Path(__file__).resolve().with_name("wlan-reference") / "ufs-freezer-model.c"


def normalized(text):
    return " ".join(re.sub(r"/\*.*?\*/", " ", text, flags=re.S).split())


def function(source, name):
    match = re.search(r"^(?:static )?(?:inline )?(?:unsigned int|int|bool|u16|void|pm_callback_t)\s+"
                      + name + r"\([^;]*?\n\{.*?\n\}", source, re.M | re.S)
    assert match, name
    return match[0]


def check_hooks(source, guard):
    # The host model supplies counters. Check the actual writers separately
    # at their submission sites, inside the locks taken by the sampler.
    def body(name):
        start = source.index(name + "(struct ufs_hba *hba")
        return normalized(source[start:source.index("\n}", start)])

    def under_lock(code, lock, sequence):
        held = code.split(lock, 1)[1].split("unlock", 1)[0]
        assert sequence in held, f"missing protected sequence after {lock}"

    xfer = body("ufshcd_send_command").split("if (hba->mcq_enabled)", 1)[1]
    single = xfer.split("} else {", 1)[1]
    under_lock(single, "spin_lock_irqsave(&hba->outstanding_lock, flags);",
               f"__set_bit(tag, &hba->outstanding_reqs); {guard} "
               "if (ufshcd_is_scsi_cmd(cmd)) hba->shiba_submitted.scsi++; "
               "else hba->shiba_submitted.mgmt++; #endif "
               "ufshcd_writel(hba, 1 << tag, REG_UTP_TRANSFER_REQ_DOOR_BELL);")
    tm = body("__ufshcd_issue_tm_cmd")
    under_lock(tm, "spin_lock_irqsave(host->host_lock, flags);",
               f"__set_bit(task_tag, &hba->outstanding_tasks); {guard} "
               "hba->shiba_submitted.tm++; #endif")
    assert tm.index("shiba_submitted.tm++") < tm.index("REG_UTP_TASK_REQ_DOOR_BELL")
    uic = body("ufshcd_dispatch_uic_cmd")
    under_lock(uic, "lockdep_assert_held(&hba->uic_cmd_mutex);",
               f"hba->active_uic_cmd = uic_cmd; {guard} hba->shiba_submitted.uic++; #endif")
    assert uic.index("shiba_submitted.uic++") < uic.index("REG_UIC_COMMAND);")
    # The model observes lock acquisition and release, but field reads have
    # no hook. Require the callback's sole bitmap read between these locks.
    retained = normalized(function(source, "shiba_ufs_retained"))
    assert retained.count("hba->outstanding_reqs") == 1
    under_lock(retained, "spin_trylock(&hba->outstanding_lock)", "hba->outstanding_reqs")
    # Four increments and two uses in the sampler, with no extra writers.
    assert normalized(source).count("shiba_submitted") == 6


def prepare(kernel, work, guard):
    header = (kernel / "include/ufs/ufshcd.h").read_text()
    api = (kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
    assert f"{guard} int shiba_ufs_check_freeze(void); #endif" in normalized(api)
    start = header.index("struct shiba_ufs_counts {")
    end = header.index("} shiba_submitted;", start) + len("} shiba_submitted;")
    assert f"{guard} {normalized(header[start:end])} #endif" in normalized(header)
    (work / "counts.h").write_text(header[start:end] + "\n")

    # Include both production busy predicates and the configuration guard.
    core = kernel / "drivers/ufs/core"
    source = (core / "ufshcd.c").read_text()
    check_hooks(source, guard)
    start = source.index("static bool ufshcd_has_pending_tasks(")
    end = source.index("static const struct ufs_dev_quirk ufs_fixups[]", start)
    checks = normalized(source[start:end])
    assert f"{guard} static int shiba_ufs_sample(" in checks
    if "#ifdef CONFIG_SHIBA_PHOSH_METER_TEST" in checks:
        reader = function(source, "shiba_meter_sample")
        block = f"#ifdef CONFIG_SHIBA_PHOSH_METER_TEST {normalized(reader)} #endif"
        assert block in checks
        checks = checks.replace(block, "", 1)
        (work / "meter.h").write_text(reader + "\n" + function(source, "shiba_ufs_check_freeze") + "\n")
    assert (checks.index('#include "shiba-ufs-queues.h"') <
            checks.index("int shiba_ufs_check_freeze(") < checks.index("#endif"))
    shutil.copyfile(core / "shiba-ufs-queues.h", work / "shiba-ufs-queues.h")
    (work / "ufs-freezer.h").write_text(source[start:end])

    # Keep the actual branch selection and error unwinding, including the
    # WLUN check. Host tests must never call a generic power transition.
    owner = "static struct task_struct *shiba_ufs_callback_owner;"
    assert f"{guard} {owner} #endif" in normalized(source)
    (work / "owner.h").write_text(owner + "\n")
    callbacks = ("ufshcd_upiu_wlun_to_scsi_wlun", "is_device_wlun",
                 "shiba_ufs_retained", "ufshcd_wl_suspend", "ufshcd_wl_resume",
                 "ufshcd_system_suspend", "ufshcd_system_resume",
                 "shiba_ufs_retained_trial")
    (work / "ufs-retained.h").write_text(
        "\n".join(function(source, name) for name in callbacks) + "\n")

    # Exercise the actual PM counter and owner cleanup in the matching
    # SCSI core, with simulated block and state transitions underneath.
    scsi = (kernel / "drivers/scsi/scsi_lib.c").read_text()
    start = scsi.index("\nint\nscsi_device_quiesce(")
    end = scsi.index("EXPORT_SYMBOL(scsi_device_quiesce);", start)
    resume = scsi.index("\nvoid scsi_device_resume(", end)
    stop = scsi.index("EXPORT_SYMBOL(scsi_device_resume);", resume)
    (work / "scsi-pm.h").write_text(scsi[start:end] + scsi[resume:stop])


def prepare_scsi(kernel, work):
    core = kernel / "drivers/ufs/core"
    scsi = kernel / "drivers/scsi"
    # The model wraps the PM tables to inject faults. Verify that the trial
    # builds and wires the same callbacks without CONFIG_PM_SLEEP.
    gate = "#if defined(CONFIG_PM_SLEEP) || defined(CONFIG_SHIBA_PHOSH_SCSI_TEST)"
    bus = normalized((scsi / "scsi_pm.c").read_text())
    assert f"{gate} static int do_scsi_suspend(" in bus
    assert ".suspend = scsi_bus_suspend, .resume = scsi_bus_resume," in bus
    assert ".suspend = sd_suspend_system, .resume = sd_resume_system," in normalized(
        (scsi / "sd.c").read_text())
    assert (f"{gate} .suspend = ufshcd_wl_suspend, .resume = ufshcd_wl_resume, #endif"
            in normalized((core / "ufshcd.c").read_text()))

    def extract(name, path, functions):
        source = path.read_text()
        (work / name).write_text("\n".join(function(source, fn) for fn in functions) + "\n")

    # Use the actual midlayer dispatch, including its own quiesce/rollback,
    # and the disk driver's normal suspend/resume paths.
    extract("bus.h", scsi / "scsi_pm.c",
            ("do_scsi_suspend", "do_scsi_resume", "scsi_dev_type_suspend",
             "scsi_bus_suspend_common", "scsi_bus_resume_common", "scsi_bus_suspend",
             "scsi_bus_resume"))
    extract("sd.h", scsi / "sd.c",
            ("sd_do_start_stop", "sd_suspend_common", "sd_suspend_system",
             "sd_resume_common", "sd_resume_system", "shiba_sd_pm_ready"))
    extract("ufs-pm.h", core / "ufshcd.c",
            ("ufshcd_upiu_wlun_to_scsi_wlun", "is_device_wlun", "ufshcd_wl_suspend",
             "ufshcd_wl_resume", "ufshcd_system_suspend", "ufshcd_system_resume"))
    shutil.copyfile(core / "shiba-scsi-pm.h", work / "shiba-scsi-pm.h")


def prepare_dpm(kernel, work, devpm, late=False, noirq=False, timer=False, idle=False, power=False):
    source = (kernel / "drivers/base/power/main.c").read_text()
    functions = ["device_complete", "dpm_complete", "device_prepare", "dpm_prepare"]
    if "int shiba_dpm_finish(" in source:
        functions.append("shiba_dpm_finish")
    functions.append("shiba_dpm_rehearse")
    end = source.index("} shiba_dpm;") + len("} shiba_dpm;")
    start = source.rindex("static struct {", 0, end)
    declarations = [source[start:end]]
    if idle:
        api = (kernel / "include/linux/soc/samsung/shiba-noirq.h").read_text()
        start = api.index("struct shiba_idle_report {")
        declarations.insert(0, api[start:api.index("};", start) + 2])
        if power and "SHIBA_PHOSH_POWER_WAIT_MS" in api:
            limits = api.split("#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST\n", 1)[1]
            declarations.append(limits.split("#ifdef CONFIG_SHIBA_PHOSH_CALLBACKS_TEST", 1)[0])
    if devpm:
        pm = (kernel / "include/linux/pm.h").read_text()
        start = pm.index("enum shiba_dpm_path {")
        declarations.append(pm[start:pm.index("};", start) + 2])
        if late:
            functions.extend(("shiba_pm_depth", "dpm_clear_superiors_direct_complete"))
        functions.extend(("device_suspend", "dpm_suspend", "device_resume", "dpm_resume"))
        if noirq:
            # The selector ignores ops with suspend and hibernation off.
            # The one-shot timer callback uses the shared PM state.
            declarations.extend(("#pragma GCC diagnostic push",
                                 '#pragma GCC diagnostic ignored "-Wunused-parameter"',
                                 function(source, "pm_noirq_op")))
            if timer:
                declarations.append(function(source, "shiba_dpm_timer_fire"))
            declarations.append("#pragma GCC diagnostic pop")
            # The noirq wrapper restores interrupts itself on partial failure.
            functions.extend(("device_resume_noirq", "dpm_noirq_resume_devices",
                              "dpm_resume_noirq", "dpm_superior_set_must_resume",
                              "device_suspend_noirq", "dpm_noirq_suspend_devices",
                              "dpm_suspend_noirq"))
            if timer:
                if "static bool shiba_dpm_wait_ready(" in source:
                    functions.append("shiba_dpm_wait_ready")
                functions.append("shiba_dpm_timer_wait")
            if power:
                functions.append("shiba_dpm_power_cycle")
            functions.append("shiba_dpm_noirq_cycle")
        if late:
            # dpm_suspend_late() itself invokes early resume on partial failure.
            functions.extend(("shiba_late_callback",
                              "device_resume_early", "dpm_resume_early",
                              "device_suspend_late", "dpm_suspend_late",
                              "shiba_dpm_pinctrl", "shiba_dpm_late_cycle"))
        functions.extend(("shiba_dpm_mark", "shiba_dpm_cycle"))
    declarations.extend(function(source, fn) for fn in functions)
    (work / "dpm.h").write_text("\n".join(declarations) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="Linux tree with the Shiba UFS freezer check")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    config = normalized((args.kernel / "drivers/soc/samsung/Kconfig").read_text())
    option = "CONFIG_SHIBA_WLAN_FREEZER_TEST"
    if "config SHIBA_PHOSH_FREEZER_TEST" in config:
        assert "config SHIBA_UFS_FREEZER_TEST def_bool SHIBA_WLAN_FREEZER_TEST || SHIBA_PHOSH_FREEZER_TEST" in config
        option = "CONFIG_SHIBA_UFS_FREEZER_TEST"
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
             f"-D{option}=1"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        prepare(args.kernel, work, "#ifdef " + option)
        binary = work / "ufs-freezer"
        subprocess.run([*cc, *flags, "-I", work, MODEL, "-o", binary], check=True)
        subprocess.run([binary], check=True, timeout=15)
        if "config SHIBA_PHOSH_METER_TEST" in config:
            subprocess.run([*cc, *flags, "-I", work, MODEL.with_name("phosh-meter-model.c"),
                            "-o", binary], check=True)
            subprocess.run([binary], check=True, timeout=15)
        if "config SHIBA_PHOSH_SCSI_TEST" in config:
            prepare_scsi(args.kernel, work)
            profiles = [[]]
            if "config SHIBA_PHOSH_DEVPM_TEST" in config:
                profiles.append(["-DCONFIG_SHIBA_PHOSH_DEVPM_TEST=1"])
            model = MODEL.with_name("scsi-pm-model.c")
            for extra in profiles:
                subprocess.run([*cc, *flags, "-DCONFIG_SHIBA_PHOSH_SCSI_TEST=1",
                                *extra, "-I", work, model, "-o", binary], check=True)
                subprocess.run([binary], check=True, timeout=15)
            if "config SHIBA_PHOSH_PREPARE_TEST" in (args.kernel / "kernel/power/Kconfig").read_text():
                model = MODEL.with_name("dpm-prepare-model.c")
                late = "-DCONFIG_SHIBA_PHOSH_LATE_TEST=1"
                noirq = "-DCONFIG_SHIBA_PHOSH_NOIRQ_TEST=1"
                timer = "-DCONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST=1"
                idle = "-DCONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST=1"
                power = "-DCONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=1"
                if "config SHIBA_PHOSH_LATE_TEST" in config:
                    profiles.append([*profiles[-1], late])
                if "config SHIBA_PHOSH_NOIRQ_TEST" in config:
                    profiles.append([*profiles[-1], noirq])
                if "config SHIBA_PHOSH_IRQ_TIMER_TEST" in config:
                    profiles.append([*profiles[-1], timer])
                if "config SHIBA_PHOSH_IDLE_LOOP_TEST" in config:
                    assert timer in profiles[-1]
                    profiles.append([*profiles[-1], idle])
                if "config SHIBA_PHOSH_POWER_WAKE_TEST" in config:
                    assert idle in profiles[-1]
                    profiles.append([*profiles[-1], power])
                for extra in profiles:
                    prepare_dpm(args.kernel, work, bool(extra), late in extra,
                                noirq in extra, timer in extra, idle in extra, power in extra)
                    subprocess.run([*cc, *flags, "-DCONFIG_SHIBA_PHOSH_PREPARE_TEST=1",
                                    *extra, "-I", work, "-isystem", args.kernel / "tools/include",
                                    model, "-o", binary], check=True)
                    subprocess.run([binary], check=True, timeout=15)


if __name__ == "__main__":
    main()
