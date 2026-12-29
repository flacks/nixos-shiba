#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay the handset Bash runner in a private tree with no system services."""

from pathlib import Path
import shutil
import subprocess
import tempfile


RUNNER = Path(__file__).resolve().parents[1] / "tools/shiba-phosh-freezer.sh"
LIMIT = "sys/power/pm_freeze_timeout"
ENDPOINT = "sys/bus/platform/devices/13120000.pcie/freezer_test"

# Keep the runner's control flow and EXIT trap. Only map its filesystem roots
# and simulated uid. The child inherits no shell functions or host PATH.
SCRIPT = RUNNER.read_text().replace("$EUID", "$MODEL_UID")
for prefix in ("/sys/", "/proc/", "/run/", "/var/tmp"):
    SCRIPT = SCRIPT.replace(prefix, "." + prefix)

STUBS = r"""
uname() { echo 7.3.11-shiba-mobile-root1; }
id() { echo 1000; }
zcat() {
    echo CONFIG_{FREEZER,SHIBA_PHOSH_FREEZER_TEST,SHIBA_UFS_FREEZER_TEST,SHIBA_WDT_DIAGNOSTICS}=y | tr ' ' '\n'
    if [[ $SCSI_CONFIG == 1 ]]; then echo CONFIG_SHIBA_PHOSH_SCSI_TEST=y; fi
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
        *'ScreenSaver GetActive') echo 'b true' ;;
        *'systemctl --user show mobi.phosh.'*) echo -e 'ActiveState=active\nMainPID=22\nNRestarts=0' ;;
        *) return 1 ;;
    esac
}
dd() {
    case "$*" in
        'if=/dev/urandom of=./var/tmp/shiba-freezer.'*' conv=excl,fsync '*)
            echo "write $2" >"${2#of=}"
            echo "write ${2##*/}" >>ops ;;
        'if=./var/tmp/shiba-freezer.'*' iflag=direct '*)
            echo "read ${1##*/}" >>ops
            cat "${1#if=}" ;;
        *) return 1 ;;
    esac
}
sync() { echo sync >>ops; }
sleep() { echo 59 >"$wd/timeleft"; }
printf() {
    if [[ $1 == '13120000.pcie\n' ]]; then
        [[ $(<"$port/driver_override") == shiba-wlan-host ]] || return 1
        ln -s "$PWD/$driver" "$port/driver" || return 1
        echo probe >>ops
    fi
    if [[ $1 == 'freeze\n' ]]; then
        echo "trigger $(<"$limit")" >>ops
        [[ $MODE != failure ]] || return 73
        echo 50 >"$wd/timeleft"
        if [[ $MODE == lost-after ]]; then
            echo suspended >./sys/bus/scsi/devices/0:0:0:49488/power/runtime_status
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


def test(mode, root, *, scsi=False):
    tools = root / "bin"
    tools.mkdir()
    for name in ("awk", "cat", "grep", "ln", "mktemp", "rm", "rmdir", "sha256sum", "tr"):
        (tools / name).symlink_to(shutil.which(name))
    (root / "var/tmp").mkdir(parents=True)
    (root / "sys/bus/pci/devices").mkdir(parents=True)
    (root / "sys/bus/platform/drivers/shiba-wlan-host").mkdir(parents=True)
    if mode == "busy":
        (root / "sys/bus/pci/devices/occupied").touch()
    cmd = "shiba.storage_follow=7 systemd.mask=shiba-wifi-boot.service"
    if mode != "ordinary":
        cmd += " shiba.phosh_freezer=1"
    scsi_config = scsi and mode != "missing-config" or mode == "unexpected-config"
    if scsi and mode != "missing-tag" or mode == "unexpected-tag":
        cmd += " shiba.phosh_scsi=1"
    if mode == "duplicate-tag":
        cmd += " shiba.phosh_scsi=1"
    files = {LIMIT: "20000\n", ENDPOINT: "", "ops": "", "proc/cmdline": cmd + "\n",
             "sys/power/state": "", "sys/bus/platform/devices/13200000.ufs/shiba_storage_ready": "closed"}
    port = Path(ENDPOINT).parent
    files[port / "driver_override"] = "(null)\n"
    files[port / "waiting_for_supplier"] = "0\n"
    for disk in "abcd":
        files[f"sys/class/block/sd{disk}/ro"] = "0" if disk == "a" else "1"
    for name, val in dict(state="active", timeout=60, nowayout=1, timeleft=57).items():
        files[f"sys/class/watchdog/watchdog0/{name}"] = f"{val}\n"
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    if scsi:
        inventory(root, mode)
    args = ["--scsi"] if scsi else []
    proc = subprocess.run([shutil.which("bash"), "--noprofile", "--norc", "-s", "--", *args], cwd=root,
                          env={"PATH": str(tools), "MODEL_UID": "0", "MODE": mode,
                               "SCSI_CONFIG": str(int(scsi_config))},
                          input=STUBS + SCRIPT, capture_output=True, text=True, timeout=5)
    assert proc.returncode == {"failure": 73, "success": 0}.get(mode, 1), (mode, proc)
    assert (root / LIMIT).read_text() == "20000\n"
    assert (root / ENDPOINT).read_text() == ("freeze\n" if mode in ("success", "lost-after") else "")
    assert not list((root / "var/tmp").iterdir())
    assert not (root / port / "link").exists()
    expected = ["probe", "lock", "write before", "read before", "sync", "trigger 2000"]
    if mode == "success":
        expected.extend(["read before", "write after", "read after"])
        assert "Watchdog seconds before=57 after=50 reloaded=59" in proc.stdout
    attempted = mode in ("success", "failure", "lost-after")
    assert (root / "ops").read_text().splitlines() == (expected if attempted else [])


for mode in ("ordinary", "busy", "failure", "success", "unexpected-config", "unexpected-tag"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp))
for mode in ("ordinary", "failure", "success", "missing-config", "missing-tag", "duplicate-tag",
             "extra", "offline", "bound", "missing-sd", "wrong-wlun", "cache", "manage", "mismatch",
             "lost-after"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp), scsi=True)
print("Phosh runner verified both profiles, SCSI inventory guards and simulated thaw recovery.")
