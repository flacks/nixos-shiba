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
zcat() { echo CONFIG_{FREEZER,SHIBA_PHOSH_FREEZER_TEST,SHIBA_UFS_FREEZER_TEST,SHIBA_WDT_DIAGNOSTICS}=y | tr ' ' '\n'; }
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
    fi
    builtin printf "$@"
}
"""


def test(mode, root):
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

    proc = subprocess.run([shutil.which("bash"), "--noprofile", "--norc", "-s"], cwd=root,
                          env={"PATH": str(tools), "MODEL_UID": "0", "MODE": mode},
                          input=STUBS + SCRIPT, capture_output=True, text=True, timeout=5)
    assert proc.returncode == {"ordinary": 1, "busy": 1, "failure": 73, "success": 0}[mode], (mode, proc)
    assert (root / LIMIT).read_text() == "20000\n"
    assert (root / ENDPOINT).read_text() == ("freeze\n" if mode == "success" else "")
    assert not list((root / "var/tmp").iterdir())
    assert not (root / port / "link").exists()
    expected = ["probe", "lock", "write before", "read before", "sync", "trigger 2000"]
    if mode == "success":
        expected.extend(["read before", "write after", "read after"])
        assert "Watchdog seconds before=57 after=50 reloaded=59" in proc.stdout
    assert (root / "ops").read_text().splitlines() == ([] if mode in ("ordinary", "busy") else expected)


for mode in ("ordinary", "busy", "failure", "success"):
    with tempfile.TemporaryDirectory() as tmp:
        test(mode, Path(tmp))
print("Phosh runner rejected ordinary boot, restored a failed trigger and passed the simulated thaw.")
