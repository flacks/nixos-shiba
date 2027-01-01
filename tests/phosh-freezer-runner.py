#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay the handset Bash runner in a private tree with no system services."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile


RUNNER = Path(__file__).resolve().parents[1] / "tools/shiba-phosh-freezer.sh"
LIMIT = "sys/power/pm_freeze_timeout"
ENDPOINT = "sys/bus/platform/devices/13120000.pcie/freezer_test"
TCPC = "sys/bus/i2c/drivers/shiba-tcpm/1-0025"
UDC = "sys/class/udc/11210000.usb"
DWC3_PM = "sys/bus/platform/devices/11210000.usb/power/runtime_status"
MANAGING = "managing irq=42 enabled=1 threads=2 cc=1 power=1 errors=0 faulted=0\n"
UNPLUGGED = "cc=0x10 power=0x08 detect=1 present=0\n"
SWITCH_OFF = "switch=0x00 role=0x0a bc_ctrl=0x81 bc_status=0x00\n"
BUSES = ("amba", "odm", "shiba-ufs-handoff", "shiba-usb-handoff")
CALLBACKS = ("exynos-pmu/15460000.system-controller", "exynos5-hsi2c/10cb0000.i2c",
             "exynos-usi/10cb00c0.usi", "exynos-usi/111d00c0.usi",
             *("simple-pm-bus/" + name for name in BUSES))
REPORT = "PM: shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4\n"
COUNTS = "PM: shiba-dpm: noirq=425 restored=425 suspend_noirq=6 resume_noirq=8\n"
TIMER = "PM: shiba-dpm: timer_ms=200 fired_us=201000 completed_us=201050 still_masked=14\n"
IDLE = "PM: shiba-dpm: idle_ms=200 fired_us=204000 returned_us=204050 entered=1 fallback=0 masked=14\n"
IRQS = "PM: shiba-dpm: irqs=14 masked=14 unmasked=14\n"
IDLE_REPORT = TIMER + IDLE + REPORT + COUNTS + IRQS
WIFI_TIMER = TIMER.replace("still_masked=14", "still_masked=13")
WIFI_IDLE = IDLE.replace("masked=14", "masked=13")
WIFI_REPORT = REPORT + COUNTS + IRQS.replace("=14", "=13")
METER_CONFIG = ("SHIBA_PHOSH_METER_TEST", "SHIBA_MAX77759_AUTO", "SHIBA_MAX77759_GAUGE", "BATTERY_MAX17042")
TICK_CONFIG = ("SHIBA_PHOSH_TICK_TEST", "NO_HZ_IDLE", "NO_HZ_COMMON", "TICK_ONESHOT")
DOMAIN_CONFIG = "SHIBA_PHOSH_DOMAIN_TEST"
DOMAIN_REPORT = "PM: shiba-dpm: domains=00,01,0f,80,ff\n"
RAIL_CONFIG = {"gpu": "SHIBA_PHOSH_GPU_METER_TEST", "main": "SHIBA_PHOSH_MAIN_METER_TEST"}
RAIL_REPORT = {"gpu": "PM: shiba-dpm: gpu_meter=20000000,2500,0,0,1\n",
               "main": "PM: shiba-dpm: main_meter=20000000,2500,1,0,2,0\n"}
SCSI_REPORT = "shiba-ufs: scsi bus suspended=7 resumed=7 disks=4 unbound=2 host=1\n"
PREPARED = "PM: shiba-dpm: prepared=440 completed=440 prepare_calls=11 complete_calls=9\n"
METER_BEFORE = "shiba-meter: phase=before current_ua=-123456 avg_ua=-100000 voltage_uv=4012000 elapsed_us=1234\n"
METER_RESUME = "shiba-meter: phase=resume current_ua=0 avg_ua=-77777 voltage_uv=3900000 elapsed_us=844\n"
METER_TAIL = "shiba-meter: phase=tail current_ua=120000 avg_ua=1000 voltage_uv=3980000 elapsed_us=781\n"
METER_TIMER = METER_BEFORE + WIFI_TIMER
METER_REPORT = WIFI_REPORT + METER_RESUME + METER_TAIL
PRE_THAW = "s3c2410-wdt 10060000.watchdog_cl0: shiba-cl0: pre-thaw left=37\n"

# Keep the runner's control flow and EXIT trap. Only map its filesystem roots
# and simulated uid. The child inherits no shell functions or host PATH.
SCRIPT = RUNNER.read_text().replace("$EUID", "$MODEL_UID")
# Rewrite only the root of a path, including /proc/sys entries.
SCRIPT = re.sub(r"(?<![\w./])/(?:sys/|proc/|run/|var/tmp)", r".\g<0>", SCRIPT)

STUBS = r"""
busctl() {
    if [[ $MODE == inhibitor ]]; then echo 's "sleep"'; else echo 's "sleep:handle-power-key"'; fi
}
uname() { echo 7.3.11-shiba-mobile-root1; }
id() { echo 1000; }
zcat() { cat "$1"; }
dmesg() {
    [[ $* == '--kernel --notime --color=never' ]] || return 1
    if [[ -e ./proc/uptime ]]; then echo '1243.80 4008.02' >./proc/uptime; fi
    if [[ $MODE == first-inactive-handoff ]]; then echo active >"$wd/state"; fi
    cat kernel-log
    [[ $MODE != dmesg-error ]]
}
model_wake() {
    local cycle=$1 irq=34 entered=1 fallback=1 elapsed=$MODEL_WAIT line delta=0
    if [[ $1 == 1 ]]; then
        if ((MODEL_POWER)); then
            fallback=0 elapsed=3500000 delta=2
        fi
        case $MODE in
            first-timeout) fallback=1 elapsed=7010000 ;;
            first-key) fallback=0 elapsed=3500000 ;;
            first-no-edge) delta=0 ;;
            first-one-edge) delta=1 ;;
            first-extra-edge) delta=3 ;;
            first-wrong-irq) irq=35 ;;
            first-not-entered) entered=0 ;;
            first-short) elapsed=249999 ;;
            first-late) elapsed=7000000 ;;
            first-cycle) cycle=2 ;;
        esac
        echo "34: 3 0 0 0 0 0 0 0 $((4+delta)) gpio-keys: KEY_POWER" >./proc/interrupts
    elif [[ $1 == 2 && $MODE == second-key || $1 == 3 && $MODE == third-key ]]; then
        fallback=0 elapsed=3500000
    elif [[ $1 == 3 && $MODE == third-early ]]; then
        elapsed=6999999
    fi
    echo "shiba-wlan-host 13120000.pcie: phosh idle cycle=$cycle begin" >>kernel-log
    if ((callbacks)); then cat timer >>kernel-log; fi
    echo "PM: shiba-dpm: idle_ms=200 fired_us=204000 returned_us=204050 entered=1 fallback=0 masked=13" >>kernel-log
    line="PM: shiba-dpm: power_irq=$irq entered=$entered fallback=$fallback returned_us=$elapsed masked=13"
    if [[ $MODE != first-missing ]]; then echo "$line" >>kernel-log; fi
    if [[ $MODE == first-duplicate ]]; then echo "$line" >>kernel-log; fi
    if ((callbacks)); then cat reports >>kernel-log; fi
}
findmnt() { echo '/dev/mapper/mobile-root ext4'; }
systemctl() {
    case "$*" in
        'show phosh.service -p User --value') echo mobile ;;
        is-system-running) echo running ;;
        'show -p LoadState --value shiba-wifi-boot.service') echo masked ;;
        'is-active --quiet phosh.service') return 0 ;;
        *) return 1 ;;
    esac
}
loginctl() {
    case "$*" in
        list-sessions*) echo 'c1 1000 mobile seat0' ;;
        *' -p Type --value') echo wayland ;;
        *' -p Active --value') echo yes ;;
        *) return 1 ;;
    esac
}
runuser() {
    case "$*" in
        *'ScreenSaver Lock') echo lock >>ops ;;
        *'ScreenSaver GetActiveTime')
            if [[ $MODE == zero-time ]]; then echo 'u 0'
            elif [[ $MODE == final-lock && -e checked ]]; then echo 'u 0'
            elif [[ $MODE == relock && -e panel ]]; then echo 'u 1'
            else echo 'u 24'; fi ;;
        *'DisplayConfig PowerSaveMode i 0')
            echo light >>ops
            if [[ $MODE == stuck-dark ]]; then echo 3 >panel; else echo 0 >panel; fi ;;
        *'DisplayConfig PowerSaveMode i 3')
            echo blank >>ops
            if [[ $MODE != no-blank ]]; then echo 3 >panel; fi ;;
        *'DisplayConfig PowerSaveMode') echo "i $(<panel)" ;;
        *'ScreenSaver GetActive') echo 'b true' ;;
        *'systemctl --user show mobi.phosh.'*)
            if [[ $MODE == final-desktop && -e checked ]]; then
                echo -e 'ActiveState=active\nMainPID=23\nNRestarts=1'
            else echo -e 'ActiveState=active\nMainPID=22\nNRestarts=0'; fi ;;
        *) return 1 ;;
    esac
}
dd() {
    case "$*" in
        'if=/dev/urandom of=./var/tmp/shiba-freezer.'*' conv=excl,fsync '*)
            [[ ! -e ${2#of=} ]] || return 1
            echo "write $2" >"${2#of=}"
            echo "write ${2##*/}" >>ops ;;
        'if=./var/tmp/shiba-freezer.'*' iflag=direct '*)
            echo "read ${1##*/}" >>ops
            cat "${1#if=}" ;;
        *) return 1 ;;
    esac
}
sync() {
    echo sync >>ops
    if [[ $MODE == high-at-trigger ]]; then echo 61 >"$wd/timeleft"; fi
    if [[ $MODE == low-at-trigger ]]; then echo 56 >"$wd/timeleft"; fi
    if [[ $MODE == stale-at-trigger ]]; then echo 'shiba-wlan-host 13120000.pcie: phosh idle cycle=2 begin' >>kernel-log; fi
    if [[ $MODE == idle-at-trigger ]]; then echo 0 >"$port/ram_idle"; fi
    if [[ $MODE == callbacks-at-trigger ]]; then cat reports >>kernel-log; fi
    if [[ $MODE == unbind-at-trigger ]]; then rm ./sys/bus/platform/devices/10cb0000.i2c/driver; fi
    if [[ $MODE == async-at-trigger ]]; then echo 1 >./sys/power/pm_async; fi
    if [[ $MODE == detached-at-trigger ]]; then echo default >./sys/class/udc/11210000.usb/state; fi
    if [[ $MODE == alert-at-trigger ]]; then echo managing >./sys/bus/i2c/drivers/shiba-tcpm/1-0025/link; fi
    if [[ $MODE == counts-at-trigger ]]; then
        echo 'managing irq=42 enabled=1 threads=3 cc=1 power=1 errors=0 faulted=0' >./sys/bus/i2c/drivers/shiba-tcpm/1-0025/link
    fi
}
echo() {
    builtin echo "$@"
    # A fresh countdown at verification, then a reload on the next sleep.
    if [[ ${1-} == 'Same locked shell and keyboard,'* && -e ./proc/uptime ]]; then
        builtin echo "$MODEL_LEFT" >"$wd/timeleft"
        if [[ $MODE == first-inactive-handoff ]]; then builtin echo inactive >"$wd/state"; fi
        case $MODE in
            first-bad-verified) builtin echo '1240.123 3999.02' >./proc/uptime ;;
            first-no-verified) rm ./proc/uptime ;;
            *) builtin echo '1240.12 3999.02' >./proc/uptime ;;
        esac
        : >verified
    fi
}
sleep() {
    # Phosh may blank while the timed trial waits for PID 1. Require
    # a fresh, verified light-up after that wait in both timer modes.
    if ((ticks)) && [[ $1 == 0.1 ]]; then echo 3 >panel; fi
    if [[ -e verified ]]; then
        case $MODE in
            first-bad-reload) echo '1241x12 4007.02' >./proc/uptime ;;
            first-no-reload) rm ./proc/uptime ;;
            *) echo '1241.12 4007.02' >./proc/uptime ;;
        esac
    fi
    if [[ $MODE == first-stale-reload && -e verified ]]; then
        echo "$MODEL_LEFT" >"$wd/timeleft"
    elif [[ $MODE == bad-feed && $1 == 0.1 ]]; then
        echo 61 >"$wd/timeleft"
    elif [[ $MODE == third-watchdog && $(<cycles) == $'1\n2\n3' ]]; then
        echo 50 >"$wd/timeleft"
    elif [[ $MODE == stale-feed ]]; then
        echo 54 >"$wd/timeleft"
    elif [[ $MODE != stuck-high && $1 == 0.1 && $(<"$wd/timeleft") == 59 ]]; then
        echo 58 >"$wd/timeleft"
    else
        echo 59 >"$wd/timeleft"
    fi
}
mkdir() {
    [[ $* == '-m700 ./run/shiba-phosh-thawed' && -e checked ]] || return 2
    echo ready >>ops
    [[ $MODE != final-mkdir ]] || return 73
    command mkdir "$@"
}
printf() {
    if [[ $1 == '20000\n' && -e ./proc/uptime ]]; then
        echo '1240.02 3999.01' >./proc/uptime
    fi
    if [[ $1 == 'Watchdog seconds before='* && ( $thaw_wifi == 1 || $wifi_resume == 1 ) &&
          $(<cycles) == "$MODEL_CYCLES" ]]; then
        : >checked
        # Change the system after the last cycle, before handing off to Wi-Fi.
        case $MODE in
            final-pci) echo busy >./sys/bus/pci/devices/other ;;
            final-scsi) echo offline >./sys/bus/scsi/devices/0:0:0:49488/state ;;
            final-ext4) echo 1 >./sys/fs/ext4/dm-0/errors_count ;;
            final-idle) echo 0 >"$port/ram_idle" ;;
            final-attempt) echo busy >./run/shiba-station/awake-attempt ;;
            final-power) echo '34: 12 0 0 0 0 0 0 0 0 gpio-keys: KEY_POWER' >./proc/interrupts ;;
            final-power-event)
                echo 'managing irq=42 enabled=1 threads=2 cc=1 power=2 errors=0 faulted=0' >./sys/bus/i2c/drivers/shiba-tcpm/1-0025/link ;;
        esac
    fi
    if [[ $1 == 'start\n' ]]; then
        echo start >>ops
        [[ $MODE != pcie-start ]] || return 73
        [[ $(<cycles) == $'1\n2\n3' && $(<"$limit") == 20000 ]] || return 2
        pci=./sys/bus/pci/devices
        ln -s "$PWD/root-port" "$pci/0000:00:00.0" || return 2
        ln -s "$PWD/wifi" "$pci/0000:01:00.0" || return 2
        echo '91: 0 0 0 0 0 0 0 0 0 GICv3 471 Level shiba-wlan-msi' >>./proc/interrupts
        case $MODE in
            pcie-vector) echo '92: GICv3 472 Level shiba-wlan-msi' >>./proc/interrupts ;;
            pcie-busy) ln -s "$PWD" wifi/driver ;;
            pcie-extra) ln -s "$PWD/root-port" "$pci/0000:02:00.0" ;;
        esac
    elif [[ $1 == 'stop\n' ]]; then
        echo stop >>ops
        [[ $MODE != pcie-stop ]] || return 73
        if [[ $MODE != pcie-leftover ]]; then rm -f ./sys/bus/pci/devices/*; fi
        if [[ $MODE != pcie-stale ]]; then
            echo '34: 0 0 0 0 0 0 0 0 0 gpio-keys: KEY_POWER' >./proc/interrupts
        fi
        if [[ $MODE == pcie-storage ]]; then echo damaged >"$dir/before"; fi
        if [[ $MODE == pcie-taint ]]; then echo 512 >./proc/sys/kernel/tainted; fi
    fi
    if [[ $1 == '13120000.pcie\n' ]]; then
        [[ $(<"$port/driver_override") == shiba-wlan-host ]] || return 1
        ln -s "$PWD/$driver" "$port/driver" || return 1
        echo probe >>ops
    fi
    if [[ $1 == 'freeze\n' || $1 == 'freeze-%d\n' || $1 == 'freeze-1-power\n' ]]; then
        echo "trigger $(<"$limit")" >>ops
        [[ $MODE != failure ]] || return 73
        if ((callbacks && !wifi_resume)); then cat reports >>kernel-log; fi
        if [[ $1 != 'freeze\n' ]]; then
            local number=1
            if [[ $1 == 'freeze-%d\n' ]]; then number=$2; fi
            echo "$number" >>cycles
            if ((wifi_resume)); then model_wake "$number"; fi
            if [[ $number == 2 ]]; then
                case $MODE in
                    second-error) return 73 ;;
                    second-power) echo '34: 1 0 0 0 0 0 0 0 0 gpio-keys: KEY_POWER' >./proc/interrupts ;;
                    second-ext4) echo 1 >./sys/fs/ext4/dm-0/errors_count ;;
                    second-irq) echo other >./sys/kernel/irq/34/actions ;;
                    second-detach) echo default >./sys/class/udc/11210000.usb/state ;;
                    second-idle) echo 0 >"$port/ram_idle" ;;
                esac
            fi
        fi
        echo "$MODEL_AFTER" >"$wd/timeleft"
        case $MODE in
            lost-after) echo suspended >./sys/bus/scsi/devices/0:0:0:49488/power/runtime_status ;;
            async-after) echo 1 >./sys/power/pm_async ;;
            detached-after) echo default >./sys/class/udc/11210000.usb/state ;;
            speed-after) echo full-speed >./sys/class/udc/11210000.usb/current_speed ;;
            extra-after) ln -s 11210000.usb ./sys/class/udc/extra ;;
            alert-after) echo managing >./sys/bus/i2c/drivers/shiba-tcpm/1-0025/link ;;
            unbind-after) rm ./sys/bus/platform/drivers/exynos-usi/111d00c0.usi ;;
            override-after) echo other >./sys/bus/platform/devices/shiba-ufs-handoff/driver_override ;;
            runtime-after) echo active >./sys/bus/platform/devices/shiba-usb-handoff/power/runtime_status ;;
            first-reattached) echo configured >./sys/class/udc/11210000.usb/state ;;
            first-cc-event)
                echo 'managing irq=42 enabled=1 threads=2 cc=2 power=1 errors=0 faulted=0' >./sys/bus/i2c/drivers/shiba-tcpm/1-0025/link ;;
            first-new-alert-irq)
                echo 'managing irq=43 enabled=1 threads=2 cc=1 power=1 errors=0 faulted=0' >./sys/bus/i2c/drivers/shiba-tcpm/1-0025/link
                command mkdir ./sys/kernel/irq/43
                rm ./sys/kernel/irq/42/actions
                echo shiba-max77759-alert >./sys/kernel/irq/43/actions ;;
        esac
        if [[ $MODEL_CYCLES != $'1\n2\n3' ]]; then
            case $MODE in
                first-bad-uptime) echo '1234.5 3456.78' >./proc/uptime ;;
                first-no-uptime) : ;;
                *) echo '1234.56 3456.78' >./proc/uptime ;;
            esac
        fi
    fi
    builtin printf "$@"
}
"""


def inventory(root, mode):
    bus = root / "sys/bus/scsi"
    devices = bus / "devices"
    for driver in ("sd", "ufs_device_wlun"):
        (bus / "drivers" / driver).mkdir(parents=True)
    for node in ("host0", "target0:0:0"):
        (devices / node).mkdir(parents=True)
    if mode == "extra":
        (devices / "0:0:0:4").mkdir()
    for lun in (0, 1, 2, 3, 49456, 49476, 49488):
        dev = devices / f"0:0:0:{lun}"
        (dev / "power").mkdir(parents=True)
        (dev / "state").write_text("offline\n" if mode == "offline" and lun == 49456 else "running\n")
        (dev / "power/runtime_status").write_text("active\n")
        if lun == 49488:
            driver = "sd" if mode == "wrong-wlun" else "ufs_device_wlun"
            (dev / "driver").symlink_to(bus / "drivers" / driver)
        elif lun in (49456, 49476):
            if mode == "bound" and lun == 49476:
                (dev / "driver").symlink_to(bus / "drivers/sd")
        else:
            if mode != "missing-sd" or lun != 2:
                (dev / "driver").symlink_to(bus / "drivers/sd")
            disk = root / "sys/class/scsi_disk" / dev.name
            disk.mkdir(parents=True)
            (disk / "device").symlink_to(dev)
            (disk / "cache_type").write_text("write back\n" if mode == "cache" and lun == 0 else "write through\n")
            (disk / "manage_system_start_stop").write_text("1\n" if mode == "manage" and lun == 1 else "0\n")
            block = root / "sys/class/block" / ("sd" + "abcd"[lun])
            (block / "device").symlink_to(devices / "0:0:0:2" if mode == "mismatch" and lun == 3 else dev)


def tick_report(tickless, counts=None):
    if tickless is None:
        return ""
    if counts is None:
        counts = range(1, 10) if tickless else [4775] * 9
    return f"PM: shiba-dpm: tickless={int(tickless)} arch_timer_irqs=" + ",".join(map(str, counts)) + "\n"


def long_reports(tickless, domains, rail_meter):
    rails = SCSI_REPORT + RAIL_REPORT[rail_meter] + PREPARED if rail_meter else ""
    return (tick_report(tickless) + (DOMAIN_REPORT if domains else "") + WIFI_REPORT + rails +
            METER_RESUME + METER_TAIL + PRE_THAW)


def prior_wakes(number, power, mode, callbacks=False, meter=False, meter_long=False, tickless=None,
                domains=False, rail_meter=None):
    """Model completed earlier invocations on the same boot, each followed by a restart."""
    log = []
    for n in range(1, number):
        key = power and n == 1 or mode == "prior-second-key" and n == 2
        elapsed = 3500000 if key else (19100000 if meter_long else 10100000 if meter else 7010000)
        log.extend([
            f"shiba-wlan-host 13120000.pcie: phosh idle cycle={n} begin",
            f"PM: shiba-dpm: power_irq=34 entered=1 fallback={int(not key)} returned_us={elapsed} masked=13",
            "shiba-wlan-host 13120000.pcie: phosh Wi-Fi restart after thaw",
        ])
    if mode == "prior-missing":
        del log[:3]
    if mode == "prior-duplicate":
        log.extend(log[-3:])
    if mode == "prior-no-restart":
        log.pop()
    if mode == "prior-out-of-order":
        log[-1], log[-2] = log[-2], log[-1]
    if mode == "prior-irq":
        log[1] = log[1].replace("power_irq=34", "power_irq=33")
    if mode == "prior-time":
        log[1] = re.sub(r"returned_us=\d+", "returned_us=249999", log[1])
    if mode == "prior-source":
        log[1] = log[1].replace("fallback=0", "fallback=2")
    if callbacks:
        timer, report = (METER_TIMER, METER_REPORT) if meter else (WIFI_TIMER, WIFI_REPORT)
        if meter_long:
            report = long_reports(tickless, domains, rail_meter)
        return "".join(timer + WIFI_IDLE + line + "\n" + report
                       if line.startswith("PM: shiba-dpm: power_irq=") else line + "\n" for line in log)
    return "".join(line + "\n" for line in log)


def test(mode, root, *, scsi=False, prepare=False, devpm=False, late=False, noirq=False, callbacks=False,
         callbacks_idle=False, irq_timer=False, idle_loop=False, power_wake=False, idle_cycles=False, thaw_pcie=False,
         thaw_wifi=False, wifi_resume=False, wifi_resume_power=False, wifi_cycle=None, prior_power=False,
         observe_reload=False, remaining=50, after=50, endurance=False, unplugged=False, meter=False, wait_us=None,
         override=None, meter_long=False, tickless=None, domains=False, rail_meter=None):
    wifi_resume = wifi_resume or wifi_resume_power or wifi_cycle is not None
    thaw_pcie = thaw_pcie or thaw_wifi
    idle_cycles = idle_cycles or thaw_pcie or wifi_resume
    power_wake = power_wake or idle_cycles
    meter_long = meter_long or tickless is not None
    meter = meter or meter_long
    unplugged = unplugged or meter
    callbacks = callbacks or callbacks_idle or meter
    idle_loop = idle_loop or power_wake or callbacks_idle
    irq_timer = irq_timer or idle_loop
    noirq = noirq or irq_timer or callbacks
    late = late or noirq
    devpm = devpm or late
    prepare = prepare or devpm
    scsi = scsi or prepare
    tools = root / "bin"
    tools.mkdir()
    for name in ("awk", "cat", "grep", "ln", "mkdir", "mktemp", "od", "rm", "rmdir", "sha256sum", "tr"):
        (tools / name).symlink_to(shutil.which(name))
    ready = root / "run/shiba-phosh-thawed"
    ready.parent.mkdir()
    if mode == "existing-thawed":
        ready.mkdir()
        (ready / "sentinel").touch()
    if mode == "symlink-thawed":
        ready.symlink_to("missing")
    (root / "var/tmp").mkdir(parents=True)
    (root / "sys/bus/pci/devices").mkdir(parents=True)
    (root / "sys/bus/platform/drivers/shiba-wlan-host").mkdir(parents=True)
    if mode == "busy":
        (root / "sys/bus/pci/devices/occupied").touch()
    cmd = "shiba.storage_follow=7 systemd.mask=shiba-wifi-boot.service"
    if mode != "ordinary":
        cmd += " shiba.phosh_freezer=1"
    config = ["FREEZER", "SHIBA_PHOSH_FREEZER_TEST", "SHIBA_UFS_FREEZER_TEST", "SHIBA_WDT_DIAGNOSTICS"]
    if scsi and mode != "missing-config" or mode == "unexpected-config":
        config.append("SHIBA_PHOSH_SCSI_TEST")
    if scsi and mode != "missing-tag" or mode == "unexpected-tag":
        cmd += " shiba.phosh_scsi=1"
    if mode == "duplicate-tag":
        cmd += " shiba.phosh_scsi=1"
    if prepare and mode != "missing-prepare-config" or mode == "unexpected-prepare-config":
        config.append("SHIBA_PHOSH_PREPARE_TEST")
    if prepare and mode != "missing-pm" or mode == "unexpected-pm":
        config.append("PM_SLEEP")
    if mode in ("HOTPLUG_CPU", "PM_SLEEP_SMP", "SUSPEND", "HIBERNATION", "HIBERNATE_CALLBACKS"):
        config.append(mode)
    if prepare and mode != "missing-prepare-tag" or mode == "unexpected-prepare-tag":
        cmd += " shiba.phosh_prepare=1"
    if mode == "duplicate-prepare-tag":
        cmd += " shiba.phosh_prepare=1"
    if devpm and mode != "missing-devpm-config" or mode == "unexpected-devpm-config":
        config.append("SHIBA_PHOSH_DEVPM_TEST")
    if devpm and mode != "missing-devpm-tag" or mode == "unexpected-devpm-tag":
        cmd += " shiba.phosh_devpm=1"
    if mode == "duplicate-devpm-tag":
        cmd += " shiba.phosh_devpm=1"
    if devpm and mode != "missing-async-tag" or mode == "unexpected-async-tag":
        cmd += " pm_async=off"
    if mode == "duplicate-async-tag":
        cmd += " pm-async=on"
    if late and mode != "missing-late-config" or mode == "unexpected-late-config":
        config.append("SHIBA_PHOSH_LATE_TEST")
    if mode == "duplicate-late-config":
        config.append("SHIBA_PHOSH_LATE_TEST")
    if late and mode != "missing-late-tag" or mode == "unexpected-late-tag":
        cmd += " shiba.phosh_late=0" if mode == "wrong-late-tag" else " shiba.phosh_late=1"
    if mode == "duplicate-late-tag":
        cmd += " shiba.phosh_late=1"
    if noirq and mode != "missing-noirq-config" or mode == "unexpected-noirq-config":
        config.append("SHIBA_PHOSH_NOIRQ_TEST")
    if mode == "duplicate-noirq-config":
        config.append("SHIBA_PHOSH_NOIRQ_TEST")
    if noirq and mode != "missing-noirq-tag" or mode == "unexpected-noirq-tag":
        cmd += " shiba.phosh_noirq=0" if mode == "wrong-noirq-tag" else " shiba.phosh_noirq=1"
    if mode == "duplicate-noirq-tag":
        cmd += " shiba.phosh_noirq=1"
    if callbacks and mode != "missing-callbacks-config" or mode == "unexpected-callbacks-config":
        config.append("SHIBA_PHOSH_CALLBACKS_TEST")
    if mode == "duplicate-callbacks-config":
        config.append("SHIBA_PHOSH_CALLBACKS_TEST")
    if callbacks and mode != "missing-callbacks-tag" or mode == "unexpected-callbacks-tag":
        cmd += " shiba.phosh_callbacks=0" if mode == "wrong-callbacks-tag" else " shiba.phosh_callbacks=1"
    if mode == "duplicate-callbacks-tag":
        cmd += " shiba.phosh_callbacks=1"
    if irq_timer and mode != "missing-timer-config" or mode == "unexpected-timer-config":
        config.append("SHIBA_PHOSH_IRQ_TIMER_TEST")
    if mode == "duplicate-timer-config":
        config.append("SHIBA_PHOSH_IRQ_TIMER_TEST")
    if irq_timer and mode != "missing-timer-tag" or mode == "unexpected-timer-tag":
        cmd += " shiba.phosh_irq_timer=0" if mode == "wrong-timer-tag" else " shiba.phosh_irq_timer=1"
    if mode == "duplicate-timer-tag":
        cmd += " shiba.phosh_irq_timer=1"
    if idle_loop and mode != "missing-idle-config" or mode == "unexpected-idle-config":
        config.append("SHIBA_PHOSH_IDLE_LOOP_TEST")
    if mode == "duplicate-idle-config":
        config.append("SHIBA_PHOSH_IDLE_LOOP_TEST")
    if idle_loop and mode != "missing-idle-tag" or mode == "unexpected-idle-tag":
        cmd += " shiba.phosh_idle_loop=0" if mode == "wrong-idle-tag" else " shiba.phosh_idle_loop=1"
    if mode == "duplicate-idle-tag":
        cmd += " shiba.phosh_idle_loop=1"
    if power_wake and mode != "missing-power-config" or mode == "unexpected-power-config":
        config.append("SHIBA_PHOSH_POWER_WAKE_TEST")
    if mode == "duplicate-power-config":
        config.append("SHIBA_PHOSH_POWER_WAKE_TEST")
    if power_wake and mode != "missing-power-tag" or mode == "unexpected-power-tag":
        cmd += " shiba.phosh_power_wake=0" if mode == "wrong-power-tag" else " shiba.phosh_power_wake=1"
    if mode == "duplicate-power-tag":
        cmd += " shiba.phosh_power_wake=1"
    if idle_cycles and mode != "missing-cycles-config" or mode == "unexpected-cycles-config":
        config.append("SHIBA_PHOSH_IDLE_CYCLES_TEST")
    if mode == "duplicate-cycles-config":
        config.append("SHIBA_PHOSH_IDLE_CYCLES_TEST")
    if idle_cycles and mode != "missing-cycles-tag" or mode == "unexpected-cycles-tag":
        cmd += " shiba.phosh_idle_cycles=0" if mode == "wrong-cycles-tag" else " shiba.phosh_idle_cycles=1"
    if mode == "duplicate-cycles-tag":
        cmd += " shiba.phosh_idle_cycles=1"
    if thaw_pcie and mode != "missing-pcie-config" or mode == "unexpected-pcie-config":
        config.append("SHIBA_PHOSH_THAW_PCIE_TEST")
    if (thaw_pcie or wifi_resume) and mode != "missing-msi":
        config.append("SHIBA_WLAN_MSI")
    if mode == "duplicate-pcie-config":
        config.append("SHIBA_PHOSH_THAW_PCIE_TEST")
    if thaw_pcie and mode != "missing-pcie-tag" or mode == "unexpected-pcie-tag":
        cmd += " shiba.phosh_thaw_pcie=0" if mode == "wrong-pcie-tag" else " shiba.phosh_thaw_pcie=1"
    if mode == "duplicate-pcie-tag":
        cmd += " shiba.phosh_thaw_pcie=1"
    if thaw_wifi and mode != "missing-wifi-config" or mode == "unexpected-wifi-config":
        config.append("SHIBA_PHOSH_THAW_WIFI_TEST")
    if mode == "duplicate-wifi-config":
        config.append("SHIBA_PHOSH_THAW_WIFI_TEST")
    if thaw_wifi and mode != "missing-wifi-tag" or mode == "unexpected-wifi-tag":
        cmd += " shiba.phosh_thaw_wifi=0" if mode == "wrong-wifi-tag" else " shiba.phosh_thaw_wifi=1"
    if mode == "duplicate-wifi-tag":
        cmd += " shiba.phosh_thaw_wifi=1"
    if wifi_resume and mode != "missing-resume-config" or mode == "unexpected-resume-config":
        config.append("SHIBA_PHOSH_WIFI_RESUME_TEST")
    if mode == "duplicate-resume-config":
        config.append("SHIBA_PHOSH_WIFI_RESUME_TEST")
    if wifi_resume and mode != "missing-awake" or mode == "unexpected-awake":
        config.append("SHIBA_WLAN_AWAKE_TEST")
    if mode == "duplicate-awake":
        config.append("SHIBA_WLAN_AWAKE_TEST")
    if mode == "wlan-freezer":
        config.append("SHIBA_WLAN_FREEZER_TEST")
    if wifi_resume and mode != "missing-resume-tag" or mode == "unexpected-resume-tag":
        cmd += " shiba.phosh_wifi_resume=0" if mode == "wrong-resume-tag" else " shiba.phosh_wifi_resume=1"
    if mode == "duplicate-resume-tag":
        cmd += " shiba.phosh_wifi_resume=1"
    if wifi_cycle and mode != "missing-round-config" or mode == "unexpected-round-config":
        config.append("SHIBA_PHOSH_WIFI_CYCLES_TEST")
    if mode == "duplicate-round-config":
        config.append("SHIBA_PHOSH_WIFI_CYCLES_TEST")
    if wifi_cycle and mode != "missing-round-tag" or mode == "unexpected-round-tag":
        cmd += " shiba.phosh_wifi_cycles=0" if mode == "wrong-round-tag" else " shiba.phosh_wifi_cycles=1"
    if mode == "duplicate-round-tag":
        cmd += " shiba.phosh_wifi_cycles=1"
    if endurance and mode != "missing-endurance-config" or mode == "unexpected-endurance-config":
        config.append("SHIBA_PHOSH_WIFI_ENDURANCE_TEST")
    if mode == "duplicate-endurance-config":
        config.append("SHIBA_PHOSH_WIFI_ENDURANCE_TEST")
    if endurance and mode != "missing-endurance-tag" or mode == "unexpected-endurance-tag":
        cmd += " shiba.phosh_wifi_endurance=0" if mode == "wrong-endurance-tag" else " shiba.phosh_wifi_endurance=1"
    if mode == "duplicate-endurance-tag":
        cmd += " shiba.phosh_wifi_endurance=1"
    if endurance or unplugged:
        # The bootloader adds its own setting. A command-line request for
        # 4M cannot substitute for the required compiled-in log capacity.
        cmd += " log_buf_len=4M" if mode == "missing-log-size" else " log_buf_len=1024K"
    if unplugged and mode != "missing-unplugged-config" or mode == "unexpected-unplugged-config":
        config.append("SHIBA_PHOSH_WIFI_UNPLUGGED_TEST")
    if mode == "duplicate-unplugged-config":
        config.append("SHIBA_PHOSH_WIFI_UNPLUGGED_TEST")
    if unplugged and mode != "missing-unplugged-tag" or mode == "unexpected-unplugged-tag":
        cmd += " shiba.phosh_wifi_unplugged=0" if mode == "wrong-unplugged-tag" else " shiba.phosh_wifi_unplugged=1"
    if mode == "duplicate-unplugged-tag":
        cmd += " shiba.phosh_wifi_unplugged=1"
    if meter_long:
        config.append("SHIBA_PHOSH_METER_LONG_TEST")
    for enabled, name in ((domains, DOMAIN_CONFIG), (rail_meter == "gpu", RAIL_CONFIG["gpu"]),
                          (rail_meter == "main", RAIL_CONFIG["main"])):
        if enabled and mode != "missing-" + name:
            config.append(name)
        if mode == "duplicate-" + name:
            config.append(name)
    if tickless is not None:
        flag = "nohz=on" if tickless else "nohz=off"
        options = {"missing-nohz": "", "bare-nohz": "nohz", "wrong-nohz": "nohz=auto",
                   "duplicate-nohz": flag + " " + flag, "mixed-nohz": "nohz=on nohz=off",
                   "late-nohz": "-- " + flag, "quoted-nohz": flag + ' "nohz=off"'}
        cmd += " " + options.get(mode, flag)
        for name in TICK_CONFIG:
            if mode != "missing-" + name:
                config.append(name)
            if mode == "duplicate-" + name:
                config.append(name)
        if mode in ("HZ_PERIODIC", "NO_HZ_FULL"):
            config.append(mode)
    for name in METER_CONFIG:
        if meter and mode != "missing-" + name:
            config.append(name)
        if mode == "duplicate-" + name:
            config.append(name)
    files = {LIMIT: "20000\n", ENDPOINT: "", "ops": "", "proc/cmdline": cmd + "\n",
             "proc/config.gz": "".join(f"CONFIG_{name}=y\n" for name in config),
             "sys/power/state": "", "sys/bus/platform/devices/13200000.ufs/shiba_storage_ready": "closed"}
    if tickless is not None and mode != "missing-hz":
        files["proc/config.gz"] += "CONFIG_HZ=100\n" if mode == "wrong-hz" else "CONFIG_HZ=250\n"
        if mode == "duplicate-hz":
            files["proc/config.gz"] += "CONFIG_HZ=250\n"
    port = Path(ENDPOINT).parent
    if mode.startswith("module-"):
        name = mode.removeprefix("module-")
        files["proc/config.gz"] = files["proc/config.gz"].replace(f"CONFIG_{name}=y", f"CONFIG_{name}=m")
    if (endurance or unplugged) and mode != "missing-log-size":
        shift = {"small-log": 20, "large-log": 23}.get(mode, 22)
        files["proc/config.gz"] += f"CONFIG_LOG_BUF_SHIFT={shift}\n"
        if mode == "duplicate-log-size":
            files["proc/config.gz"] += "CONFIG_LOG_BUF_SHIFT=22\n"
    if mode == "wrong-wifi-config":
        files["proc/config.gz"] = files["proc/config.gz"].replace("THAW_WIFI_TEST=y", "THAW_WIFI_TEST=m")
    if callbacks:
        if mode == "wrong-callbacks-config":
            files["proc/config.gz"] = files["proc/config.gz"].replace("CALLBACKS_TEST=y", "CALLBACKS_TEST=m")
        platform = root / "sys/bus/platform"
        for binding in CALLBACKS:
            target = platform / "drivers" / binding
            dev = platform / "devices" / target.name
            dev.mkdir(parents=True)
            target.parent.mkdir(exist_ok=True)
            if mode != "missing-" + target.name:
                target.symlink_to(dev)
                (dev / "driver").symlink_to(target.parent)
            if target.name in BUSES:
                files[f"sys/bus/platform/devices/{target.name}/driver_override"] = "(null)\n"
                files[f"sys/bus/platform/devices/{target.name}/power/runtime_status"] = "unsupported\n"
        if mode == "extra-callback":
            (platform / "drivers/exynos-usi/other.usi").symlink_to(dev)
        if mode == "extra-bus":
            (platform / "drivers/simple-pm-bus/other").symlink_to(dev)
        files["kernel-log"] = REPORT if mode == "stale-callbacks" else "PM: unrelated message\n"
        files["reports"] = IDLE_REPORT if callbacks_idle else REPORT + COUNTS
        if wifi_cycle:
            files["timer"] = METER_TIMER if meter else WIFI_TIMER
            files["reports"] = METER_REPORT if meter else WIFI_REPORT
            if meter_long:
                files["reports"] = long_reports(tickless, domains, rail_meter)
    files[port / "driver_override"] = "(null)\n"
    files[port / "waiting_for_supplier"] = "0\n"
    if wifi_resume:
        (root / port).mkdir(parents=True)
        (root / "run/shiba-station").mkdir()
        if mode != "unbound-host":
            driver = root / "sys/bus/platform/drivers/shiba-wlan-host"
            (root / port / "driver").symlink_to(root if mode == "other-host" else driver)
        if mode != "no-override":
            files[port / "driver_override"] = "shiba-wlan-host\n"
        files[port / "ram_idle"] = "0\n" if mode == "host-busy" else f"{wifi_cycle or 1}\n"
        if mode == "stale-idle":
            files[port / "ram_idle"] = "1\n"
        if mode == "wrong-round-config":
            files["proc/config.gz"] = files["proc/config.gz"].replace("WIFI_CYCLES_TEST=y", "WIFI_CYCLES_TEST=m")
        if mode == "wrong-endurance-config":
            files["proc/config.gz"] = files["proc/config.gz"].replace("WIFI_ENDURANCE_TEST=y", "WIFI_ENDURANCE_TEST=m")
        if mode == "wrong-unplugged-config":
            files["proc/config.gz"] = files["proc/config.gz"].replace("WIFI_UNPLUGGED_TEST=y", "WIFI_UNPLUGGED_TEST=m")
        if mode == "stale-attempt":
            files["run/shiba-station/awake-attempt"] = "started\n"
        if mode == "stale-ifindex":
            files["run/shiba-station/ifindex"] = "4\n"
        if mode == "missing-endpoint":
            del files[ENDPOINT]
        if mode == "station-online":
            files["run/shiba-station/online"] = "1\n"
        if mode == "has-wlan":
            (root / "sys/class/net/wlan0").mkdir(parents=True)
        if mode == "has-dhd":
            (root / "sys/bus/pci/drivers/pcieh").mkdir(parents=True)
        if mode == "wrong-resume-config":
            files["proc/config.gz"] = files["proc/config.gz"].replace("WIFI_RESUME_TEST=y", "WIFI_RESUME_TEST=m")
    if devpm:
        files["sys/power/pm_async"] = "1\n" if mode == "async" else "0\n"
        if mode != "missing-udc":
            udc = "sys/class/udc/other" if mode == "wrong-udc" else UDC
            files[udc + "/state"] = "default\n" if mode == "detached" else "configured\n"
            files[udc + "/current_speed"] = "full-speed\n" if mode == "speed" else "high-speed\n"
            if unplugged:
                files[udc + "/state"] = "not attached\n"
                files[udc + "/current_speed"] = "high-speed\n" if wifi_cycle == 2 else "UNKNOWN\n"
                files[DWC3_PM] = "active\n"
                files["sys/class/net/usb0/carrier"] = "0\n"
                (root / "sys/class/typec/port0").mkdir(parents=True)
                if mode == "dangling-partner":
                    (root / "sys/class/typec/port0-partner").symlink_to("missing")
        if mode == "extra-udc":
            files["sys/class/udc/extra/state"] = "configured\n"
    if noirq:
        name = "sys/bus/i2c/drivers/shiba-tcpm"
        value = "armed irq=42 enabled=1 threads=0 cc=0 power=0 errors=0 faulted=0\n"
        if unplugged:
            value = MANAGING
            files[TCPC + "/status"] = UNPLUGGED
            files[TCPC + "/data_path"] = SWITCH_OFF
        if mode != "missing-alert":
            files[TCPC + "/link"] = value.replace("threads=0", "threads=1") if mode == "alert" else value
        if mode == "second-alert":
            files[f"{name}/2-0025/link"] = value
        files["sys/kernel/irq/42/actions"] = "other" if mode == "wrong-alert" else "shiba-max77759-alert"
        files["sys/kernel/irq/31/actions"] = "other" if mode == "missing-ufs" else "ufshcd"
        files["sys/kernel/irq/32/actions"] = "dwc3,other" if mode == "shared-usb" else "dwc3"
        if mode == "second-usb":
            files["sys/kernel/irq/33/actions"] = "dwc3"
    if power_wake:
        files["sys/kernel/irq/34/actions"] = "other" if mode == "no-key" else "gpio-keys: KEY_POWER"
        files["sys/kernel/irq/34/chip_name"] = "gpa6" if mode == "chip" else "gpa4"
        files["sys/kernel/irq/34/hwirq"] = "1" if mode == "line" else "0"
        if mode == "another-key":
            for field in ("actions", "chip_name", "hwirq"):
                files["sys/kernel/irq/35/" + field] = files["sys/kernel/irq/34/" + field]
    if idle_cycles:
        files["proc/interrupts"] = "34: 0 0 0 0 0 0 0 0 0 gpio-keys: KEY_POWER\n"
        if wifi_resume:
            irq = 35 if mode == "mismatched-irq" else 34
            files["proc/interrupts"] = f"{irq}: 3 0 0 0 0 0 0 0 4 gpio-keys: KEY_POWER\n"
            files.setdefault("kernel-log", "PM: unrelated message\n")
            if wifi_cycle:
                files["kernel-log"] += prior_wakes(wifi_cycle, prior_power, mode, callbacks, meter,
                                                   meter_long, tickless, domains, rail_meter)
            if mode == "stale-report":
                files["kernel-log"] += "PM: shiba-dpm: power_irq=34 entered=1 fallback=0 returned_us=3500000 masked=13\n"
        if mode == "stale-msi":
            files["proc/interrupts"] += "91: 0 0 0 0 0 0 0 0 0 GICv3 471 Level shiba-wlan-msi\n"
        files["sys/fs/ext4/dm-0/errors_count"] = "0\n"
        files["cycles"] = ""
    if thaw_pcie:
        files[port / "link"] = ""
        files[port / "chip_id"] = "60034399" if mode == "pcie-chip" else "60034398"
        files["proc/sys/kernel/tainted"] = "4"
        files["root-port/vendor"] = "0x144d"
        files["root-port/device"] = "0xa5a5"
        files["wifi/vendor"] = "0x14e4"
        files["wifi/device"] = "0x4444"
        files["wifi/subsystem_device"] = "0x4398"
        files["wifi/revision"] = "0x04" if mode == "pcie-revision" else "0x03"
        for fn in ("root-port", "wifi"):
            files[fn + "/config"] = "\0" * 4 + ("\6" if mode == "pcie-master-" + fn else "\2") + "\0"
    for disk in "abcd":
        files[f"sys/class/block/sd{disk}/ro"] = "0" if disk == "a" else "1"
    for name, val in dict(state="active", timeout=60, nowayout=1, timeleft=57).items():
        files[f"sys/class/watchdog/watchdog0/{name}"] = f"{val}\n"
    if override:
        files.update(override)
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    if scsi:
        inventory(root, mode)
    args = (["--wifi-resume-power"] if wifi_resume_power else ["--wifi-resume"] if wifi_resume
            else ["--thaw-wifi"] if thaw_wifi else ["--thaw-pcie"] if thaw_pcie
            else ["--idle-cycles"] if idle_cycles else ["--callbacks-idle"] if callbacks_idle
            else ["--power-wake"] if power_wake else ["--idle-loop"] if idle_loop
            else ["--irq-timer"] if irq_timer else ["--callbacks"] if callbacks else ["--noirq"] if noirq
            else ["--late"] if late else ["--devpm"] if devpm else ["--prepare"] if prepare
            else ["--scsi"] if scsi else [])
    if wifi_cycle:
        args = ["--wifi-cycles-power" if wifi_resume_power else "--wifi-cycles", str(wifi_cycle)]
        if callbacks or mode == "callbacks-on-cycles":
            args[0] = "--wifi-callbacks-power" if wifi_resume_power else "--wifi-callbacks"
            if mode == "cycles-on-callbacks":
                args[0] = "--wifi-cycles"
            if mode == "power-on-callbacks":
                args[0] = "--wifi-cycles-power"
        if endurance:
            args[0] = "--wifi-endurance-power" if mode == "endurance-power" else "--wifi-endurance"
        if unplugged:
            args[0] = "--wifi-callbacks-unplugged" if callbacks else "--wifi-unplugged"
            if (meter and mode != "combined-on-meter") or mode == "meter-on-combined":
                args[0] = "--wifi-meter"
                if meter_long and mode != "short-on-long" or mode == "long-on-short":
                    args[0] += "-long"
                if (tickless is not None and mode != "long-on-ticks") or mode == "ticks-on-long":
                    args[0] = "--wifi-ticks"
                if (domains and mode != "ticks-on-domains") or mode == "domains-on-ticks":
                    args[0] = "--wifi-domains"
                if rail_meter and mode != "domains-on-meter":
                    args[0] = f"--wifi-{rail_meter}-meter"
                for source in RAIL_CONFIG:
                    if mode in (source + "-on-domains", source + "-on-meter"):
                        args[0] = f"--wifi-{source}-meter"
            if wifi_resume_power or mode == "unplugged-power":
                args[0] += "-power"
            if mode == "plain-on-combined":
                args[0] = "--wifi-unplugged"
            if mode == "wired-on-combined":
                args[0] = "--wifi-callbacks"
        if mode == "missing-number":
            args.pop()
        if mode == "extra-number":
            args.append("1")
        if mode.startswith("invalid-number-"):
            args[1] = mode.removeprefix("invalid-number-")
    if mode == "round-on-resume":
        args = ["--wifi-cycles", "1"]
    if mode == "callbacks-on-idle":
        args = ["--callbacks"]
    if mode == "idle-on-callbacks":
        args = ["--callbacks-idle"]
    if mode == "mixed":
        args.append("--scsi")
    if mode == "mixed-pcie":
        args.append("--thaw-pcie")
    if mode == "pcie-on-wifi":
        args = ["--thaw-pcie"]
    if mode == "mixed-wifi":
        args.append("--thaw-wifi")
    if mode == "mixed-resume":
        args.append("--wifi-resume")
    if mode == "resume-on-wifi":
        args = ["--wifi-resume"]
    if mode == "cycles-on-resume":
        args = ["--idle-cycles"]
    if observe_reload:
        args.append("--observe-reload")
    if mode == "duplicate-observe":
        args.append("--observe-reload")
    cycles = [str(wifi_cycle)] if wifi_cycle else ["1", "2", "3"]
    if wait_us is None:
        wait_us = 19100000 if meter_long else 10100000 if meter else 7010000
    proc = subprocess.run([shutil.which("bash"), "--noprofile", "--norc", "-s", "--", *args], cwd=root,
                          env={"PATH": str(tools), "MODEL_UID": "0", "MODE": mode,
                               "MODEL_LEFT": str(remaining), "MODEL_AFTER": str(after),
                               "MODEL_WAIT": str(wait_us),
                               "MODEL_CYCLES": "\n".join(cycles),
                               "MODEL_POWER": str(int(wifi_resume_power))},
                          input=STUBS + SCRIPT, capture_output=True, text=True, timeout=5)
    assert proc.returncode == {"failure": 73, "second-error": 73, "pcie-start": 73,
                               "pcie-stop": 73, "final-mkdir": 73, "success": 0}.get(mode, 1), (mode, proc)
    if meter_long:
        after = 37  # The last count before thaw, even when PID 1 already reloaded.
    immediate = (observe_reload and isinstance(remaining, int) and isinstance(after, int)
                 and (remaining > after or remaining >= 42))
    report = f"Watchdog seconds before={59 if power_wake else 57} after={after} "
    report += f"handoff={remaining if immediate else 59}" if observe_reload else "reloaded=59"
    if wifi_cycle and mode == "success":
        assert proc.stdout.count("uptime=") == 3
        last = "Handoff" if observe_reload else "Reload"
        stamp = "1240.12" if immediate else "1241.12"
        assert proc.stdout.endswith(f"\nThaw uptime=1234.56\nVerified uptime=1240.12\n{last} uptime={stamp}\n")
    else:
        assert "uptime=" not in proc.stdout
    assert (root / LIMIT).read_text() == "20000\n"
    triggered = mode in ("success", "lost-after", "async-after", "detached-after", "speed-after", "extra-after",
                         "alert-after", "unbind-after", "bad-callbacks", "override-after", "runtime-after")
    assert not list((root / "var/tmp").iterdir())
    if mode == "existing-thawed":
        assert (ready / "sentinel").exists()
    elif mode == "symlink-thawed":
        assert ready.readlink() == Path("missing")
    elif (thaw_wifi or wifi_resume) and mode == "success":
        assert ready.is_dir() and not ready.is_symlink() and ready.stat().st_mode & 0o7777 == 0o700
        assert not list(ready.iterdir())
    else:
        assert not ready.exists() and not ready.is_symlink()
    pcie_run = thaw_pcie and not thaw_wifi and (mode == "success" or mode.startswith("pcie-"))
    if thaw_pcie:
        steps = [op for op in (root / "ops").read_text().splitlines() if op in ("start", "stop")]
        assert steps == (["start"] if mode == "pcie-start" else ["start", "stop"] if pcie_run else [])
        assert ("BCM4398 enumerated" in proc.stdout) == (mode == "success" and not thaw_wifi)
        if thaw_wifi:
            assert not (root / port / "link").read_text()
    else:
        assert not (root / port / "link").exists()
    if wifi_resume:
        assert not (root / "sys/bus/platform/drivers_probe").exists()
        assert (root / port / "driver_override").read_text() == files[port / "driver_override"]
    if idle_cycles:
        first = mode.startswith("first-")
        second = mode.startswith("second-") and mode not in ("second-alert", "second-usb")
        third = mode in ("third-watchdog", "third-early", "third-key")
        final = mode.startswith("final-")
        if wifi_cycle:
            count = int(triggered or final or first or second or third)
            completed = int(mode == "success" or final)
        else:
            count = 3 if mode == "success" or pcie_run or final or third else 2 if second else int(first or triggered)
            completed = 3 if mode == "success" or pcie_run or final else 2 if third else int(second)
        assert (root / "cycles").read_text().splitlines() == cycles[:count], (mode, proc)
        endpoint = "" if not count or mode == "second-error" else f"freeze-{cycles[count-1]}\n"
        if count and callbacks and wifi_resume_power and wifi_cycle == 1:
            endpoint = "freeze-1-power\n"
        if mode == "missing-endpoint":
            assert not (root / ENDPOINT).exists()
        else:
            assert (root / ENDPOINT).read_text() == endpoint
        reports = [line for line in proc.stdout.splitlines() if line.startswith("Watchdog seconds")]
        assert reports == [report] * completed
        if final or third:
            assert (root / "ops").read_text().splitlines().count("ready") == int(mode == "final-mkdir")
            return
        if first or second or (pcie_run and mode != "success"):
            return
    else:
        assert (root / ENDPOINT).read_text() == ("freeze\n" if triggered else "")
    expected = ["probe", "lock", "write before", "read before", "sync", "trigger 2000"]
    if mode == "success":
        expected.extend(["read before", "write after", "read after"])
        assert report in proc.stdout
    if mode in ("async-at-trigger", "detached-at-trigger", "alert-at-trigger", "counts-at-trigger",
                "unbind-at-trigger", "callbacks-at-trigger"):
        expected.pop()
    elif not triggered and mode != "failure":
        expected.clear()
    if power_wake:
        expected = [op for op in expected if op != "lock"]
        if mode == "zero-time":
            expected = ["probe"]
        elif mode in ("stale-feed", "bad-feed", "stuck-high", "relock", "stuck-dark"):
            expected = ["probe", "write before", "read before", "light"]
        elif mode in ("no-blank", "idle-at-trigger", "stale-at-trigger", "callbacks-at-trigger",
                      "high-at-trigger", "low-at-trigger"):
            expected = ["probe", "write before", "read before", "light", "sync", "blank", "light"]
        elif "sync" in expected:
            expected.insert(expected.index("sync"), "light")
            if "trigger 2000" in expected:
                i = expected.index("trigger 2000")
                expected.insert(i, "blank")
                expected.insert(i + 2, "light")
    if idle_cycles and mode == "success":
        expected = ["probe"] + expected[1:] * len(cycles)
        if thaw_wifi or wifi_resume:
            expected.append("ready")
        elif thaw_pcie:
            expected += ["write before", "read before", "start", "stop", "read before", "write after", "read after"]
    if wifi_resume:
        expected = [op for op in expected if op != "probe"]
    assert (root / "ops").read_text().splitlines() == expected, (mode, proc, expected)


pre_resume = ("unexpected-resume-config", "unexpected-resume-tag", "unexpected-awake")
pre_wifi = ("unexpected-wifi-config", "unexpected-wifi-tag", *pre_resume)
pre_pcie = ("unexpected-pcie-config", "unexpected-pcie-tag", *pre_wifi)
pre_cycles = ("unexpected-cycles-config", "unexpected-cycles-tag", *pre_pcie)
pre_power = ("unexpected-power-config", "unexpected-power-tag", *pre_cycles)
pre_idle = ("unexpected-idle-config", "unexpected-idle-tag", *pre_power)
pre_timer = ("unexpected-timer-config", "unexpected-timer-tag", *pre_idle)
pre_noirq = ("unexpected-noirq-config", "unexpected-noirq-tag", *pre_timer)
pre_late = ("unexpected-late-config", "unexpected-late-tag", *pre_noirq)
older = ("unexpected-devpm-config", "unexpected-devpm-tag", "unexpected-async-tag", *pre_late)
legacy = ("unexpected-prepare-tag", "unexpected-prepare-config", "unexpected-pm", *older)
for mode in ("ordinary", "busy", "failure", "success", "unexpected-config", "unexpected-tag", *legacy):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp))
prepare_only = ("missing-prepare-tag", "duplicate-prepare-tag", "missing-prepare-config", "missing-pm",
                "mixed", "HOTPLUG_CPU", "PM_SLEEP_SMP", "SUSPEND", "HIBERNATION", "HIBERNATE_CALLBACKS")
devpm_only = ("missing-devpm-tag", "missing-devpm-config", "duplicate-devpm-tag", "missing-async-tag",
              "duplicate-async-tag", "async", "missing-udc", "wrong-udc", "extra-udc", "detached", "speed",
              "async-at-trigger", "detached-at-trigger", "async-after", "detached-after", "speed-after", "extra-after")
late_only = ("missing-late-tag", "missing-late-config", "duplicate-late-tag", "duplicate-late-config",
             "wrong-late-tag")
noirq_only = ("missing-noirq-tag", "missing-noirq-config", "duplicate-noirq-tag", "duplicate-noirq-config",
              "wrong-noirq-tag", "missing-alert", "second-alert", "alert", "wrong-alert",
              "alert-at-trigger", "alert-after", "missing-ufs", "second-usb", "shared-usb")
callbacks_only = ("missing-callbacks-tag", "missing-callbacks-config", "wrong-callbacks-tag",
                  "wrong-callbacks-config", "duplicate-callbacks-tag", "duplicate-callbacks-config",
                  "stale-callbacks", "callbacks-at-trigger", "dmesg-error", "extra-callback",
                  "unbind-at-trigger", "unbind-after", "extra-bus", "override-after", "runtime-after",
                  *("missing-" + Path(item).name for item in CALLBACKS))
timer_only = ("missing-timer-tag", "missing-timer-config", "duplicate-timer-tag", "duplicate-timer-config",
              "wrong-timer-tag")
idle_only = ("missing-idle-tag", "missing-idle-config", "duplicate-idle-tag", "duplicate-idle-config",
             "wrong-idle-tag")
power_only = ("missing-power-tag", "duplicate-power-tag", "wrong-power-tag", "missing-power-config",
              "duplicate-power-config", "no-key", "chip", "line", "another-key", "inhibitor",
              "stale-feed", "stuck-high", "no-blank", "zero-time", "relock", "stuck-dark")
early = prepare_only + devpm_only + late_only + noirq_only + timer_only + idle_only
cycles_only = ("missing-cycles-tag", "duplicate-cycles-tag", "wrong-cycles-tag", "missing-cycles-config",
               "duplicate-cycles-config", "second-error", "second-power", "second-ext4", "second-irq", "second-detach")
pcie_guards = ("missing-pcie-tag", "wrong-pcie-tag", "duplicate-pcie-tag", "missing-pcie-config",
               "duplicate-pcie-config", "missing-msi")
pcie_only = ("pcie-start", "pcie-chip", "pcie-vector", "pcie-busy",
             "pcie-extra", "pcie-master-root-port", "pcie-master-wifi", "pcie-revision", "pcie-stop",
             "pcie-leftover", "pcie-stale", "pcie-storage", "pcie-taint")
handoff = ("existing-thawed", "symlink-thawed", "third-watchdog", "final-pci", "final-scsi",
           "final-ext4", "final-lock", "final-desktop", "final-mkdir")
wifi_only = ("missing-wifi-tag", "wrong-wifi-tag", "duplicate-wifi-tag", "missing-wifi-config",
             "wrong-wifi-config", "duplicate-wifi-config", "mixed-pcie", "pcie-on-wifi", "resume-on-wifi")
resume_only = ("missing-resume-tag", "wrong-resume-tag", "duplicate-resume-tag", "missing-resume-config",
               "wrong-resume-config", "duplicate-resume-config", "missing-msi", "missing-awake", "duplicate-awake",
               "wlan-freezer", "mixed-pcie", "mixed-wifi", "cycles-on-resume", "unexpected-pcie-tag",
               "unexpected-pcie-config", "unexpected-wifi-tag", "unexpected-wifi-config",
               "unbound-host", "other-host", "no-override", "host-busy", "stale-attempt", "station-online",
               "has-wlan", "has-dhd", "second-idle", "final-idle", "final-attempt", "stale-ifindex",
               "stale-msi", "missing-endpoint", "stale-report", "mismatched-irq", "dmesg-error",
               "first-wrong-irq", "first-not-entered", "first-missing", "first-duplicate", "first-cycle",
               "second-key", "third-early", "final-power",
               "unexpected-round-tag", "unexpected-round-config", "round-on-resume")
physical_only = ("mixed-resume", "first-timeout", "first-no-edge", "first-one-edge", "first-extra-edge",
                 "first-short", "first-late")
round_only = ("missing-round-tag", "wrong-round-tag", "duplicate-round-tag", "missing-round-config",
              "wrong-round-config", "duplicate-round-config", "missing-number", "extra-number",
              "invalid-number-", "invalid-number-01", "invalid-number-0", "invalid-number-4",
              "invalid-number--1", "invalid-number-2+1", "mixed-resume", "resume-on-wifi",
              "missing-resume-tag", "missing-resume-config", "missing-awake", "existing-thawed",
              "symlink-thawed", "zero-time", "inhibitor", "stale-report", "failure",
              "first-bad-uptime", "first-no-uptime", "first-bad-verified", "first-no-verified",
              "first-bad-reload", "first-no-reload", "first-stale-reload")
for number, key, prior, cases in (
        (1, False, False, round_only + ("first-key", "first-extra-edge")),
        (1, True, False, physical_only + ("missing-number", "extra-number", "final-power")),
        (2, False, False, ("prior-missing", "prior-no-restart", "prior-time", "stale-at-trigger",
                           "idle-at-trigger", "second-error", "second-idle", "second-key", "second-power")),
        (2, False, True, ("prior-source", "prior-irq", "prior-time", "prior-out-of-order", "prior-duplicate")),
        (3, False, False, ("prior-second-key", "stale-idle", "third-early", "final-idle", "final-lock")),
        (3, False, True, ("prior-second-key", "final-desktop", "final-mkdir", "final-power")),
        (2, True, False, ("key-after-first",)),
        (3, True, False, ("key-after-first",))):
    for mode in cases if key and number > 1 else ("success", *cases):
        with tempfile.TemporaryDirectory() as tmp:
            test(mode, Path(tmp), wifi_cycle=number, wifi_resume_power=key, prior_power=prior)

# The callback profile can request Power only on the first round.
for number in (1, 2, 3):
    for observe in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            test("success", Path(tmp), wifi_cycle=number, callbacks=True, observe_reload=observe)
        if number > 1:
            with tempfile.TemporaryDirectory() as tmp:
                test("success", Path(tmp), wifi_cycle=number, callbacks=True, observe_reload=observe, prior_power=True)
for mode in ("success", *physical_only, "first-wrong-irq", "first-not-entered", "first-duplicate", "first-missing",
             "missing-number", "extra-number", "invalid-number-01", "duplicate-observe", "final-power",
             "missing-callbacks-tag", "missing-callbacks-config", "power-on-callbacks"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, callbacks=True, wifi_resume_power=True, observe_reload=True)
with tempfile.TemporaryDirectory() as tmp:
    test("missing-observe", Path(tmp), wifi_cycle=1, callbacks=True, wifi_resume_power=True)
for number in (2, 3):
    with tempfile.TemporaryDirectory() as tmp:
        test("key-after-first", Path(tmp), wifi_cycle=number, callbacks=True, wifi_resume_power=True, observe_reload=True)
for mode in (*callbacks_only, *timer_only, *idle_only, "missing-round-config", "missing-round-tag",
             "missing-power-config", "missing-power-tag", "unexpected-endurance-config", "unexpected-endurance-tag",
             "unexpected-unplugged-config", "unexpected-unplugged-tag", "missing-number", "extra-number",
             "invalid-number-0", "invalid-number-01", "invalid-number-4", "duplicate-observe",
             "cycles-on-callbacks", "power-on-callbacks", "first-key", "first-extra-edge", "first-missing",
             "first-duplicate", "first-not-entered", "first-cycle", "first-wrong-irq", "first-short", "final-lock"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, callbacks=True, observe_reload=True)
with tempfile.TemporaryDirectory() as tmp:
    test("callbacks-on-cycles", Path(tmp), wifi_cycle=1)
for mode in ("prior-second-key", "prior-missing", "prior-duplicate", "prior-no-restart",
             "prior-out-of-order", "prior-time", "prior-irq", "third-early", "third-key", "final-power"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=3, callbacks=True)
for mode in ("prior-source", "prior-time", "prior-irq", "prior-out-of-order", "prior-no-restart",
             "second-key", "second-power"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=2, callbacks=True, prior_power=True)
for old, new in (("returned_us=3500000", "returned_us=7000000"),
                 ("fallback=0 returned_us=3500000", "fallback=1 returned_us=3500000")):
    with tempfile.TemporaryDirectory() as tmp:
        stale = prior_wakes(3, True, "", callbacks=True).replace(old, new, 1)
        test("bad-history", Path(tmp), wifi_cycle=3, callbacks=True, override={"kernel-log": stale})
for field, bad in (("timer", ""), ("timer", TIMER), ("timer", WIFI_TIMER * 2),
                   ("reports", WIFI_REPORT.replace("buses=4/4", "buses=3/4")),
                   ("reports", WIFI_REPORT.replace("resume_noirq=8", "resume_noirq=7")),
                   ("reports", WIFI_REPORT.replace("unmasked=13", "unmasked=14")),
                   ("reports", WIFI_REPORT + "shiba-wlan-host 13120000.pcie: phosh Wi-Fi restart after thaw\n")):
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-callbacks", Path(tmp), wifi_cycle=2, callbacks=True, override={field: bad})
for old, new in ((REPORT, ""), (COUNTS, COUNTS * 2), (WIFI_TIMER + WIFI_IDLE, WIFI_IDLE + WIFI_TIMER),
                 (WIFI_TIMER, TIMER), (WIFI_IDLE, IDLE), (REPORT + COUNTS, COUNTS + REPORT),
                 ("suspend_noirq=6", "suspend_noirq=2"), ("returned_us=7010000", "returned_us=7500000"),
                 ("pmu=1/1", "pmu=1/0"), ("irqs=13", "irqs=14"), ("cycle=2", "cycle=1")):
    with tempfile.TemporaryDirectory() as tmp:
        stale = prior_wakes(3, False, "", callbacks=True).replace(old, new, 1)
        test("bad-history", Path(tmp), wifi_cycle=3, callbacks=True, override={"kernel-log": stale})

# Only the numbered worker can keep observing PID 1's watchdog feed.
for profile in ({}, {"idle_cycles": True}, {"wifi_resume": True}, {"wifi_resume_power": True}):
    with tempfile.TemporaryDirectory() as tmp:
        test("unexpected-observe", Path(tmp), observe_reload=True, **profile)
for number, key, after, remaining in (
        (1, False, 50, 50), (1, True, 50, 42), (2, False, 50, 41),
        (3, False, 50, 60), (1, False, 40, 41)):
    with tempfile.TemporaryDirectory() as tmp:
        test("success", Path(tmp), wifi_cycle=number, wifi_resume_power=key,
             observe_reload=True, after=after, remaining=remaining)
for mode in ("duplicate-observe", "missing-number", "mixed-resume", "bad-feed", "low-at-trigger",
             "high-at-trigger", "first-inactive-handoff", "first-wrong-irq", "first-key", "lost-after",
             "final-power", "final-ext4", "final-lock", "final-desktop"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, observe_reload=True)
for mode in ("first-stale-reload", "first-bad-reload", "first-no-reload"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, observe_reload=True, remaining=41)
for after in (30, 59, 61, "40+2"):
    with tempfile.TemporaryDirectory() as tmp:
        test("first-invalid-after", Path(tmp), wifi_cycle=1, observe_reload=True, after=after)
for remaining in (0, 61, -1, "042", "42 ", "42+1", ""):
    with tempfile.TemporaryDirectory() as tmp:
        test("first-invalid-left", Path(tmp), wifi_cycle=1, observe_reload=True, remaining=remaining)

for number in (1, 3, 4, 9, 10, 19, 20, 29, 30):
    with tempfile.TemporaryDirectory() as tmp:
        test("success", Path(tmp), wifi_cycle=number, endurance=True, observe_reload=True)
for mode in ("missing-endurance-config", "wrong-endurance-config", "duplicate-endurance-config",
             "missing-endurance-tag", "wrong-endurance-tag", "duplicate-endurance-tag",
             "missing-log-size", "small-log", "large-log", "duplicate-log-size", "missing-round-config",
             "missing-round-tag", "missing-number", "extra-number", "duplicate-observe",
             "invalid-number-01", "invalid-number-0", "invalid-number-31", "invalid-number-2+1",
             "endurance-power", "first-key", "first-extra-edge", "first-inactive-handoff"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, endurance=True, observe_reload=True)
for mode in ("prior-power", "prior-second-key", "prior-missing", "prior-duplicate", "prior-no-restart",
             "prior-out-of-order", "stale-idle", "stale-at-trigger", "final-power", "final-lock"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=30, endurance=True, observe_reload=True, prior_power=mode == "prior-power")
with tempfile.TemporaryDirectory() as tmp:
    test("missing-observe", Path(tmp), wifi_cycle=1, endurance=True)
for mode in ("unexpected-endurance-tag", "unexpected-endurance-config"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, observe_reload=True)

# Replay all three rounds with USB physically absent. The second wake
# retains a cached high speed. The first and third use UNKNOWN.
usb_cases = ("missing-log-size", "small-log", "large-log", "duplicate-log-size",
             "missing-unplugged-config", "wrong-unplugged-config", "duplicate-unplugged-config",
             "missing-unplugged-tag", "wrong-unplugged-tag", "duplicate-unplugged-tag",
             "missing-round-tag", "missing-round-config", "unexpected-endurance-tag",
             "unexpected-endurance-config", "duplicate-observe", "missing-number", "extra-number",
             "invalid-number-0", "invalid-number-01", "invalid-number-4",
             "missing-udc", "extra-udc", "wrong-udc", "missing-alert", "second-alert", "wrong-alert",
             "missing-ufs", "shared-usb", "second-usb", "dangling-partner", "counts-at-trigger",
             "first-reattached", "first-cc-event", "first-new-alert-irq", "first-extra-edge",
             "final-power-event", "final-desktop", "final-lock", "final-ext4", "final-power")
for callbacks, key, meter in ((False, False, False), (True, False, False), (True, True, False), (True, False, True)):
    profile = dict(unplugged=True, callbacks=callbacks, wifi_resume_power=key, meter=meter)
    for number in (1, 2, 3):
        for cc in ("0x10", "0x30"):
            with tempfile.TemporaryDirectory() as tmp:
                test("success", Path(tmp), wifi_cycle=number, observe_reload=True, prior_power=key and number > 1,
                     override={TCPC + "/status": UNPLUGGED.replace("0x10", cc)}, **profile)
    extra = (*callbacks_only, "plain-on-combined", "wired-on-combined") if callbacks else ("unplugged-power",)
    source = (*physical_only, "first-wrong-irq", "first-not-entered") if key else ("first-key",)
    for mode in (*usb_cases, *extra, *source):
        with tempfile.TemporaryDirectory() as tmp:
            test(mode, Path(tmp), wifi_cycle=1, observe_reload=True, **profile)
    with tempfile.TemporaryDirectory() as tmp:
        test("missing-observe", Path(tmp), wifi_cycle=1, **profile)
    for number in (2, 3):
        with tempfile.TemporaryDirectory() as tmp:
            test("prior-wrong-wake", Path(tmp), wifi_cycle=number, observe_reload=True, prior_power=not key, **profile)
    for mode in ("prior-second-key", "prior-time", "prior-irq", "third-key"):
        with tempfile.TemporaryDirectory() as tmp:
            test(mode, Path(tmp), wifi_cycle=3, observe_reload=True, prior_power=key, **profile)
    with tempfile.TemporaryDirectory() as tmp:
        test("second-key", Path(tmp), wifi_cycle=2, observe_reload=True, prior_power=key, **profile)

# The metered image and the seven-second control share boot flags. Check
# profile selection, the full history and the fresh records before handoff.
meter_profile = dict(meter=True, observe_reload=True)
long_profile = dict(meter_long=True, observe_reload=True)
with tempfile.TemporaryDirectory() as tmp:
    test("ticks-on-long", Path(tmp), wifi_cycle=1, **long_profile)
with tempfile.TemporaryDirectory() as tmp:
    test("bad-callbacks", Path(tmp), wifi_cycle=2, **long_profile,
         override={"reports": tick_report(True) + METER_REPORT + PRE_THAW})
for name in TICK_CONFIG:
    for issue in ("missing-", "duplicate-", "module-"):
        with tempfile.TemporaryDirectory() as tmp:
            test(issue + name, Path(tmp), wifi_cycle=1, tickless=True, observe_reload=True)
for mode in ("missing-nohz", "bare-nohz", "wrong-nohz", "duplicate-nohz", "mixed-nohz", "late-nohz",
             "quoted-nohz", "missing-hz", "wrong-hz", "duplicate-hz", "HZ_PERIODIC", "NO_HZ_FULL",
             "long-on-ticks", "missing-observe", "duplicate-observe", "invalid-number-4", "unplugged-power",
             "first-key", "first-invalid-time"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, tickless=True, observe_reload=mode != "missing-observe",
             wait_us=10100000 if mode == "first-invalid-time" else None)
for tickless in (True, False):
    tick_profile = dict(tickless=tickless, observe_reload=True)
    for n in (1, 2, 3):
        with tempfile.TemporaryDirectory() as tmp:
            test("success", Path(tmp), wifi_cycle=n, **tick_profile)
    # 19.1 s is 4775 ticks at 250 Hz. Test both inclusive per-CPU edges
    # and the exclusive aggregate limit, including a single-microsecond change.
    if tickless:
        good = ((19100000, [0] * 8 + [1]), (19100000, [4966] + [0] * 8),
                (19100000, [4775] * 8 + [4774]), (19100001, [4775] * 9))
        bad = ([0] * 9, [4967] + [0] * 8, [4775] * 9, [4776] * 9)
    else:
        good = ((19100000, [4770] * 8 + [4780]), (18000000, [4500] * 9))
        bad = ([4769] + [4775] * 8, [4775] * 8 + [4781], [0] * 9)
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-callbacks", Path(tmp), wifi_cycle=1, wait_us=19100001, **tick_profile,
                 override={"reports": tick_report(False, [4770] * 9) + METER_REPORT + PRE_THAW})
    tail = METER_REPORT + PRE_THAW
    for wait, counts in good:
        with tempfile.TemporaryDirectory() as tmp:
            test("success", Path(tmp), wifi_cycle=2, wait_us=wait, **tick_profile,
                 override={"reports": tick_report(tickless, counts) + tail})
    ticks = tick_report(tickless)
    inverse = ticks.replace(f"tickless={int(tickless)}", f"tickless={int(not tickless)}")
    history = prior_wakes(3, False, "", True, True, True, tickless)
    for wrong in ("", ticks * 2, ticks.replace("irqs=", "irqs=0"), ticks.replace("irqs=", "irqs=-"),
                  ticks.rsplit(",", 1)[0] + "\n", ticks.rstrip() + ",1\n", ticks.rstrip() + " extra\n",
                  inverse, tick_report(not tickless), *(tick_report(tickless, counts) for counts in bad)):
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-callbacks", Path(tmp), wifi_cycle=2, override={"reports": wrong + tail}, **tick_profile)
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-history", Path(tmp), wifi_cycle=3,
                 override={"kernel-log": history.replace(ticks, wrong, 1)}, **tick_profile)
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-callbacks", Path(tmp), wifi_cycle=2,
             override={"reports": tail.replace(REPORT, REPORT + ticks)}, **tick_profile)
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-history", Path(tmp), wifi_cycle=3,
             override={"kernel-log": history.replace(ticks + REPORT, REPORT + ticks, 1)}, **tick_profile)
domain_profile = dict(domains=True, tickless=True, observe_reload=True)
for n in (1, 2, 3):
    with tempfile.TemporaryDirectory() as tmp:
        test("success", Path(tmp), wifi_cycle=n, **domain_profile)
for mode in ("missing-" + DOMAIN_CONFIG, "duplicate-" + DOMAIN_CONFIG, "module-" + DOMAIN_CONFIG,
             "missing-nohz", "duplicate-nohz", "mixed-nohz", "late-nohz", "ticks-on-domains",
             "duplicate-observe", "invalid-number-4", "unplugged-power", "missing-SHIBA_PHOSH_TICK_TEST"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, **domain_profile)
with tempfile.TemporaryDirectory() as tmp:
    test("missing-observe", Path(tmp), wifi_cycle=1, tickless=True, domains=True)
with tempfile.TemporaryDirectory() as tmp:
    test("periodic-domains", Path(tmp), wifi_cycle=1, tickless=False, domains=True, observe_reload=True)
with tempfile.TemporaryDirectory() as tmp:
    test("domains-on-ticks", Path(tmp), wifi_cycle=1, tickless=True, observe_reload=True)
ticks = tick_report(True)
tail = METER_REPORT + PRE_THAW
history = prior_wakes(3, False, "", callbacks=True, meter=True, meter_long=True, tickless=True, domains=True)
with tempfile.TemporaryDirectory() as tmp:
    test("bad-callbacks", Path(tmp), wifi_cycle=1, tickless=True, observe_reload=True,
         override={"reports": ticks + DOMAIN_REPORT + tail})
for wrong in (ticks, ticks + DOMAIN_REPORT * 2, DOMAIN_REPORT + ticks, ticks + "other\n" + DOMAIN_REPORT,
              ticks + DOMAIN_REPORT + "other\n", tick_report(False) + DOMAIN_REPORT,
              ticks + DOMAIN_REPORT.replace("0f", "0F"), ticks + DOMAIN_REPORT.replace("0f", "0"),
              ticks + DOMAIN_REPORT.replace("0f,", ""), ticks + DOMAIN_REPORT.replace("ff", "ff,00"),
              ticks + DOMAIN_REPORT.replace("ff", "100"), ticks + DOMAIN_REPORT.replace("ff", "ff ")):
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-callbacks", Path(tmp), wifi_cycle=2, override={"reports": wrong + tail}, **domain_profile)
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-history", Path(tmp), wifi_cycle=3,
             override={"kernel-log": history.replace(ticks + DOMAIN_REPORT, wrong, 1)}, **domain_profile)
waits_us = 201050 + 204050 + 19100000
for source, other in (("gpu", "main"), ("main", "gpu")):
    profile = dict(domain_profile, rail_meter=source)
    for n in (1, 2, 3):
        with tempfile.TemporaryDirectory() as tmp:
            test("success", Path(tmp), wifi_cycle=n, **profile)
    name = RAIL_CONFIG[source]
    for mode in ("missing-" + name, "duplicate-" + name, "module-" + name, "domains-on-meter",
                 "duplicate-" + RAIL_CONFIG[other], other + "-on-meter", "missing-" + DOMAIN_CONFIG,
                 "mixed-nohz", "unplugged-power", "invalid-number-4"):
        with tempfile.TemporaryDirectory() as tmp:
            test(mode, Path(tmp), wifi_cycle=1, **profile)
    with tempfile.TemporaryDirectory() as tmp:
        test(source + "-on-domains", Path(tmp), wifi_cycle=1, **domain_profile)
    reports = long_reports(tickless=True, domains=True, rail_meter=source)
    history = prior_wakes(3, False, "", callbacks=True, meter=True, meter_long=True,
                          tickless=True, domains=True, rail_meter=source)
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-callbacks", Path(tmp), wifi_cycle=2, override={"reports": reports}, **domain_profile)
    marker = RAIL_REPORT[source]
    prefix = f"PM: shiba-dpm: {source}_meter="
    values = "0,0,1" if source == "gpu" else "1,0,2,0"
    edge_values = f"{2**41 - 1},1,1" + (",0" if source == "main" else "")
    for us, count in ((waits_us, 2438), (23000000, 2875), (20000000, 2375), (20000000, 2625)):
        with tempfile.TemporaryDirectory() as tmp:
            edge = prefix + f"{us},{count},{edge_values}\n"
            test("success", Path(tmp), wifi_cycle=1, override={"reports": reports.replace(marker, edge)}, **profile)
    bad_sums = ["1,1,0", "0,-1,1", "0,0,1 ", "0,0,1,2"] if source == "gpu" else [
        "0,1,2,3", "1,2,0,4", "1,0,1,-1", "1,0,1,0 ", "1,0,1", "1,0,1,0,0"]
    digits = values.split(",")
    for i in range(len(digits)):
        bad_sums.append(",".join(digits[:i] + [str(2**41)] + digits[i + 1:]))
    wrong = ["", marker * 2, marker + "other\n", RAIL_REPORT[other], marker + RAIL_REPORT[other]]
    wrong.extend(prefix + f"20000000,2500,{bad}\n" for bad in bad_sums)
    wrong.extend(prefix + f"{bad},{values}\n" for bad in (
        f"{waits_us - 1},2438", "16999999,2125", "23000001,2875", "20000001,2375",
        "19999999,2625", "20000000,02500"))
    corrupt = [(marker, bad) for bad in wrong]
    corrupt.extend((PREPARED, bad) for bad in (
        "PM: shiba-dpm: prepared=440\n", PREPARED.replace("completed=440", "completed=441"),
        PREPARED.replace(" complete_calls=9", ""), PREPARED.replace("prepare_calls=11", "prepare_calls=441")))
    for old, bad in corrupt:
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-callbacks", Path(tmp), wifi_cycle=2, override={"reports": reports.replace(old, bad)}, **profile)
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-history", Path(tmp), wifi_cycle=3, override={"kernel-log": history.replace(old, bad, 1)}, **profile)
for n, post, left in ((1, 60, 59), (2, 37, 36), (3, 36, 55)):
    with tempfile.TemporaryDirectory() as tmp:
        test("success", Path(tmp), wifi_cycle=n, after=post, remaining=left, **long_profile)
for wait in (10100000, 17999999, 18000000, 20499999, 20500000):
    with tempfile.TemporaryDirectory() as tmp:
        test("success" if 18000000 <= wait < 20500000 else "first-invalid-time",
             Path(tmp), wifi_cycle=1, wait_us=wait, **long_profile)
for wrong in ("", PRE_THAW * 2, PRE_THAW.replace("37", "30"), PRE_THAW.replace("37", "42"),
              PRE_THAW.replace("37", "037"), PRE_THAW.replace("cl0:", "cl1:")):
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-callbacks", Path(tmp), wifi_cycle=2, override={"reports": METER_REPORT + wrong}, **long_profile)
with tempfile.TemporaryDirectory() as tmp:
    test("short-on-long", Path(tmp), wifi_cycle=1, **long_profile)
with tempfile.TemporaryDirectory() as tmp:
    test("long-on-short", Path(tmp), wifi_cycle=1, **meter_profile)
with tempfile.TemporaryDirectory() as tmp:
    test("first-invalid-after", Path(tmp), wifi_cycle=1, after=30, **long_profile)
with tempfile.TemporaryDirectory() as tmp:
    stale = prior_wakes(3, False, "", True, True, True).replace(PRE_THAW, "", 1)
    test("bad-history", Path(tmp), wifi_cycle=3, override={"kernel-log": stale}, **long_profile)
for name in METER_CONFIG:
    for issue in ("missing-", "duplicate-", "module-"):
        with tempfile.TemporaryDirectory() as tmp:
            test(issue + name, Path(tmp), wifi_cycle=1, **meter_profile)
for mode in ("combined-on-meter", "unplugged-power", "first-wrong-irq", "first-not-entered"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), wifi_cycle=1, **meter_profile)
with tempfile.TemporaryDirectory() as tmp:
    test("meter-on-combined", Path(tmp), wifi_cycle=1, unplugged=True, callbacks=True, observe_reload=True)
with tempfile.TemporaryDirectory() as tmp:
    test("bad-callbacks", Path(tmp), wifi_cycle=1, unplugged=True, callbacks=True, observe_reload=True,
         override={"timer": METER_TIMER, "reports": METER_REPORT})
for ua, uv, us in ((-10000000, 3000000, 1), (10000000, 4600000, 100000)):
    timer = (METER_TIMER.replace("-123456", str(ua)).replace("avg_ua=-100000", f"avg_ua={-ua}")
             .replace("4012000", str(uv)).replace("elapsed_us=1234", f"elapsed_us={us}"))
    with tempfile.TemporaryDirectory() as tmp:
        test("success", Path(tmp), wifi_cycle=1, override={"timer": timer}, **meter_profile)
for wait in (7010000, 9999999, 10000000, 10499999, 10500000):
    with tempfile.TemporaryDirectory() as tmp:
        test("success" if 10000000 <= wait < 10500000 else "first-invalid-time",
             Path(tmp), wifi_cycle=1, wait_us=wait, **meter_profile)
history = prior_wakes(3, False, "", callbacks=True, meter=True)
for field, original, changes in (
        ("timer", METER_TIMER, ((METER_BEFORE, ""), (METER_BEFORE, METER_BEFORE * 2),
                                (METER_TIMER, WIFI_TIMER + METER_BEFORE), ("phase=before", "phase=resume"),
                                ("-123456", "0123456"), ("-100000", "-0"), ("-100000", "-0123"),
                                ("-123456", "-10000001"), ("-100000", "10000001"), ("4012000", "2999999"))),
        ("reports", METER_REPORT, ((METER_RESUME, ""), (METER_TAIL, ""), (METER_TAIL, METER_TAIL * 2),
                                   (METER_RESUME + METER_TAIL, METER_TAIL + METER_RESUME),
                                   ("phase=resume", "phase=before"), ("3980000", "4600001"),
                                   ("elapsed_us=844", "elapsed_us=0"), ("elapsed_us=781", "elapsed_us=100001"),
                                   ("elapsed_us=781", "elapsed_us=781 extra")))):
    for old, new in changes:
        assert old in original
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-callbacks", Path(tmp), wifi_cycle=2, override={field: original.replace(old, new, 1)},
                 **meter_profile)
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-history", Path(tmp), wifi_cycle=3, override={"kernel-log": history.replace(old, new, 1)},
                 **meter_profile)
with tempfile.TemporaryDirectory() as tmp:
    test("bad-history", Path(tmp), wifi_cycle=3, override={"kernel-log": history.replace("10100000", "7010000", 1)},
         **meter_profile)

for field, bad in (("timer", TIMER), ("reports", WIFI_REPORT.replace(REPORT, "")),
                   ("reports", WIFI_REPORT.replace("resume_noirq=8", "resume_noirq=7")),
                   ("reports", WIFI_REPORT.replace("irqs=13", "irqs=14"))):
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-callbacks", Path(tmp), wifi_cycle=2, unplugged=True, callbacks=True, observe_reload=True,
             override={field: bad})
for mode in ("unexpected-unplugged-tag", "unexpected-unplugged-config"):
    for endurance in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            test(mode, Path(tmp), wifi_cycle=1, endurance=endurance, observe_reload=True)
for path, value in ((UDC + "/state", "configured"), (UDC + "/current_speed", "full-speed"),
                    (UDC + "/current_speed", "unknown"), (DWC3_PM, "suspended"),
                    ("sys/class/net/usb0/carrier", "1"), ("sys/class/typec/port0-partner", "attached")):
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-detach", Path(tmp), wifi_cycle=1, unplugged=True, observe_reload=True, override={path: value})
for path, original, changes in (
        ("link", MANAGING, (("managing", "armed"), ("irq=42", "irq=0"), ("enabled=1", "enabled=0"),
                            ("threads=2", "threads=0"), ("threads=2", "threads=4294967296"),
                            ("cc=1", "cc=0"), ("power=1", "power=0"), ("cc=1", "cc=3"),
                            ("power=1", "power=3"), ("errors=0", "errors=1"), ("faulted=0", "faulted=1"))),
        ("status", UNPLUGGED, (("0x10", "0x0f"), ("0x10", "0x11"), ("0x10", "0x13"),
                               ("0x10", "0x20"), ("0x10", "0x2f"), ("0x10", "0x31"),
                               ("0x08", "0x18"), ("0x08", "0x09"), ("0x08", "0x04"),
                               ("detect=1", "detect=0"), ("present=0", "present=1"))),
        ("status", UNPLUGGED.replace("0x10", "0x30"), (("0x08", "0x18"), ("0x08", "0x0c"))),
        ("data_path", SWITCH_OFF, (("switch=0x00", "switch=0x09"), ("role=0x0a", "role=0x0e"),
                                   ("bc_ctrl=0x81", "bc_ctrl=0x01"), ("bc_status=0x00", "bc_status=0x40"),
                                   ("bc_status=0x00", "bc_status=0x01"), ("bc_status=0x00", "bc_status=0x02")))):
    for old, new in changes:
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-detach", Path(tmp), wifi_cycle=1, unplugged=True, observe_reload=True,
                 override={TCPC + "/" + path: original.replace(old, new)})

for bus in BUSES:
    for field, value in (("driver_override", "simple-pm-bus"), ("power/runtime_status", "suspended")):
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-bus", Path(tmp), callbacks=True, override={f"sys/bus/platform/devices/{bus}/{field}": value})
for bad in (COUNTS, REPORT, REPORT + REPORT + COUNTS, REPORT + COUNTS * 2,
            REPORT.replace("usi=2", "usi=1") + COUNTS, REPORT.replace("pmu=1/1", "pmu=0/1") + COUNTS,
            REPORT.replace("i2c=1/1", "i2c=1/0") + COUNTS, REPORT + COUNTS.replace("restored=425", "restored=424"),
            REPORT.replace("buses=4/4", "buses=3/4") + COUNTS, REPORT.replace("buses=4/4", "buses=4/3") + COUNTS,
            REPORT + COUNTS.replace("suspend_noirq=6", "suspend_noirq=2"),
            REPORT + COUNTS.replace("resume_noirq=8", "resume_noirq=4")):
    for idle in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            test("bad-callbacks", Path(tmp), callbacks=True, callbacks_idle=idle,
                 override={"reports": TIMER + IDLE + bad + IRQS if idle else bad})
with tempfile.TemporaryDirectory() as tmp:
    test("bad-callbacks", Path(tmp), callbacks=True, override={"reports": IDLE_REPORT})
for old, new in ((TIMER, ""), (IDLE, ""), (IRQS, ""), (TIMER, TIMER * 2), (IDLE, IDLE * 2), (IRQS, IRQS * 2),
                 (TIMER + IDLE, IDLE + TIMER), ("timer_ms=200", "timer_ms=100"), ("idle_ms=200", "idle_ms=300"),
                 ("201000", "199999"), ("201050", "200999"), ("201050", "500000"), ("204000", "199999"),
                 ("204050", "203999"), ("204050", "420000"), ("204050", "204050x"), ("entered=1", "entered=0"),
                 ("fallback=0", "fallback=1"), ("still_masked=14", "still_masked=13"),
                 ("fallback=0 masked=14", "fallback=0 masked=13"),
                 ("irqs=14", "irqs=13"), ("unmasked=14", "unmasked=13"), (REPORT, "PM: shiba-dpm: power_irq=34\n" + REPORT)):
    with tempfile.TemporaryDirectory() as tmp:
        test("bad-callbacks", Path(tmp), callbacks_idle=True, override={"reports": IDLE_REPORT.replace(old, new)})
for profile, cases in (("scsi", legacy), ("prepare", prepare_only + older),
                       ("devpm", prepare_only + devpm_only + pre_late),
                       ("late", prepare_only + devpm_only + late_only + pre_noirq),
                       ("noirq", prepare_only + devpm_only + late_only + noirq_only + pre_timer),
                       ("callbacks", prepare_only + devpm_only + late_only + noirq_only + pre_timer + callbacks_only
                        + ("idle-on-callbacks",)),
                       ("callbacks_idle", early + pre_power + callbacks_only + ("callbacks-on-idle",)),
                       ("irq_timer", prepare_only + devpm_only + late_only + noirq_only + timer_only + pre_idle),
                       ("idle_loop", early + pre_power), ("power_wake", early + power_only + pre_cycles),
                       ("idle_cycles", early + power_only + cycles_only + pre_pcie),
                       ("thaw_pcie", early + power_only + cycles_only + pcie_guards + pcie_only + pre_wifi),
                       ("thaw_wifi", early + power_only + cycles_only + pcie_guards + wifi_only + handoff + pre_resume),
                       ("wifi_resume", early + power_only + cycles_only + resume_only + handoff + ("first-key",)),
                       ("wifi_resume_power", early + power_only + cycles_only + resume_only + handoff + physical_only)):
    unexpected = () if profile in ("callbacks", "callbacks_idle") else ("unexpected-callbacks-config", "unexpected-callbacks-tag")
    for mode in ("ordinary", "failure", "success", "missing-config", "missing-tag", "duplicate-tag",
                 "extra", "offline", "bound", "missing-sd", "wrong-wlun", "cache", "manage", "mismatch",
                 "lost-after", *cases, *unexpected):
        with tempfile.TemporaryDirectory() as tmp:
            test(mode, Path(tmp), **{profile: True})
print("Phosh runner verified timer counts, noirq callbacks, meter readings, wake order, PCIe cleanup and Wi-Fi handoff.")
