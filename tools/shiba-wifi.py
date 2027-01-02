#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Manage a private profile and operate the Shiba Wi-Fi test driver over USB."""
import argparse
import getpass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import resource
import runpy
import stat
import subprocess
import sys
import tempfile
import warnings


NAME = "shiba-wifi-test"
SAVED = "station.cred"


def station(ssid, password, wpa3):
    name = ssid.encode("utf-8")
    secret = password.encode("utf-8")
    if not 1 <= len(name) <= 32 or b"\x00" in name:
        raise ValueError("Use a network name of 1 to 32 bytes.")
    if not 8 <= len(secret) <= 63 or any(c < 32 or c == 127 for c in secret):
        raise ValueError("Use a Personal passphrase of 8 to 63 bytes without control characters.")
    # The quoted PSK field in wpa_supplicant.conf is a literal. An SSID
    # uses the hex representation so punctuation has no special meaning.
    mode = "key_mgmt=SAE\n    ieee80211w=2" if wpa3 else "key_mgmt=WPA-PSK\n    ieee80211w=1"
    return (f"update_config=0\nnetwork={{\n    ssid={name.hex()}\n    proto=RSN\n"
            f'    {mode}\n    psk="{password}"\n}}\n').encode("utf-8")


def credential(action, data):
    result = subprocess.run(
        ["systemd-creds", action, "--user", "--name=" + NAME, "--no-ask-password", "-", "-"],
        input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=25)
    if result.returncode or not result.stdout:
        raise ValueError("The workstation could not process the user credential.")
    return result.stdout


def private(path, mode, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or stat.S_IMODE(info.st_mode) != mode or
            info.st_uid != os.geteuid() or (not directory and info.st_nlink != 1)):
        raise ValueError("Unexpected owner, type or mode in private Wi-Fi storage.")


def profile(home, create=False):
    root = home / ".local/share/pixel8-shiba-usb"
    private(root, 0o700, True)
    directory = root / "wifi-test-1"
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    private(directory, 0o700, True)
    return directory / SAVED


def save(path, data):
    encrypted = credential("encrypt", data)
    if data in encrypted or credential("decrypt", encrypted) != data:
        raise ValueError("Credential verification failed.")
    with tempfile.NamedTemporaryFile(dir=path.parent) as out:
        out.write(encrypted)
        out.flush()
        os.fsync(out.fileno())
        # Never overwrite an existing profile, even on concurrent enrollment.
        os.link(out.name, path)


def enroll(wpa3):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError("Run this command in a private interactive terminal.")
    path = profile(Path.home(), create=True)
    if os.path.lexists(path):
        raise ValueError("A profile already exists. To replace it run shiba-wifi forget first.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        ssid = getpass.getpass("Wi-Fi network name (hidden) ")
        password = getpass.getpass("Wi-Fi passphrase (hidden) ")
        data = station(ssid, password, wpa3)
        if getpass.getpass("Repeat passphrase (hidden) ") != password:
            raise ValueError("Passphrases did not match.")
    save(path, data)
    print("Encrypted test profile saved and verified on this workstation.")


# Do not pass commands from the network to the shell or print raw remote output.
REJOIN_STATE = ("rejoin-stop-associating", "rejoin-stop-completed")
REJOIN_UNTRACED = ("stop-timed", *REJOIN_STATE)
REJOIN_SAMPLE = ("rejoin-stop-sample", "rejoin-stop-sample-wait", *REJOIN_STATE)
REJOIN_STOP = ("rejoin-stop", "rejoin-stop-ready", "rejoin-stop-pending",
               "rejoin-stop-wait", "stop-timed", *REJOIN_SAMPLE)
REJOIN = ("rejoin-early", "rejoin-wait") + REJOIN_STOP
INDIVIDUAL = ("phosh-rejoin", "phosh-power-rejoin")
PHOSH_BATCH = ("phosh-cycle", "phosh-power-cycle")
STANDBY_SHORT = ("phosh-standby", "phosh-power-standby")
CALLBACKS = "phosh-wifi-callbacks"
CALLBACKS_POWER = "phosh-wifi-callbacks-power"
CALLBACKS_UNPLUGGED = "phosh-wifi-callbacks-unplugged"
CALLBACKS_UNPLUGGED_POWER = "phosh-wifi-callbacks-unplugged-power"
METER = "phosh-wifi-meter"
METER_LONG = "phosh-wifi-meter-long"
TICKS = "phosh-wifi-ticks"
DOMAINS = "phosh-wifi-domains"
GPU_METER = "phosh-wifi-gpu-meter"
MAIN_METER = "phosh-wifi-main-meter"
ENDURANCE = "phosh-endurance"
UNPLUGGED = "phosh-unplugged"
ENDURANCE_CYCLES = 30
STANDBY = STANDBY_SHORT + (CALLBACKS, CALLBACKS_POWER, ENDURANCE, UNPLUGGED, CALLBACKS_UNPLUGGED,
                            CALLBACKS_UNPLUGGED_POWER, METER, METER_LONG, TICKS, DOMAINS, GPU_METER, MAIN_METER)
RESULT = ("standby-result",)
PHOSH = PHOSH_BATCH + INDIVIDUAL + STANDBY
ACTIONS = REJOIN + PHOSH + RESULT + ("launch", "online", "status", "traffic", "reconnect", "cycle", "baseline",
           "freezer-cycle", "skb-stream", "skb-burst", "stop")
AWAKE = ("awake-start", "awake-stop")
THAW = ("thaw-start", "thaw-stop")
RADIO = ("activate", "deactivate") + AWAKE + THAW
PERSIST = ("provision", "unprovision")
WITH_ASSETS = PHOSH + ("activate", "provision", "awake-start", "freezer-cycle", "thaw-start")
START = ("launch", "online")


def checked_report(raw, action="status"):
    report = json.loads(raw)
    flags = {"active", "associated", "ipv4"}
    counters = {"tx_bytes", "rx_bytes", "tx_errors", "rx_errors"}
    rates = {"tx_bits_per_second", "rx_bits_per_second", "tx_bytes", "rx_bytes"}
    if not isinstance(report, dict) or report.pop("ok", None) is not True:
        raise ValueError
    if action not in ACTIONS:
        raise ValueError
    if action == "traffic":
        if set(report) != rates or not all(report.values()):
            raise ValueError
    elif set(report) not in (flags, flags | counters):
        raise ValueError
    elif action in START + PHOSH + RESULT + ("reconnect", "cycle", "freezer-cycle") and not all(report[k] for k in flags):
        raise ValueError
    elif action == "stop" and any(report[k] for k in flags):
        raise ValueError
    for name, value in report.items():
        if name in flags:
            if type(value) is not bool:
                raise ValueError
        elif type(value) is not int or not 0 <= value < 2**64:
            raise ValueError
    return report


def layout():
    tool = Path(__file__).resolve().with_name("shiba-wlan-layout.py")
    return runpy.run_path(str(tool))["VARIANTS"]["4398-d0-na"]


def firmware_files(folder):
    expected = layout()
    if (not folder.is_absolute() or folder.resolve(strict=True) != folder
            or "NIX_BUILD_TOP" in os.environ or folder.is_relative_to("/nix")
            or folder.is_relative_to(os.environ.get("NIX_STORE_DIR", "/nix/store"))):
        raise ValueError
    for path in (folder, *folder.parents):
        if (any(os.path.lexists(path / name) for name in (".git", ".hg", ".svn", ".jj"))
                or ((path / "HEAD").exists() and (path / "objects").is_dir())):
            raise ValueError
    private(folder.parent, 0o700, True)
    private(folder, 0o700, True)
    if set(os.listdir(folder)) != set(expected):
        raise ValueError
    files = {}
    for name, size in expected.items():
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9._]+", name):
            raise ValueError
        fd = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (info.st_mode != stat.S_IFREG | 0o400 or info.st_uid != os.getuid()
                    or info.st_nlink != 1 or info.st_size != size):
                raise ValueError
            files[name] = stream.read(size + 1)
            if len(files[name]) != size:
                raise ValueError
    return files


RADIO_PREPARE = r"""
umask 077
ulimit -c 0
test "$(id -u)" = 0
test "$(stat -fc %T /run)" = tmpfs
test ! -e /proc/swaps || test "$(wc -l </proc/swaps)" = 1
tr ' ' '\n' </proc/cmdline | grep -Fxq pcie_aspm=off
"""

RADIO_LOCK = r"""
exec 9>>/run/shiba-station/lock
flock -n 9
"""

HELD_LOCK = r"""
test "/proc/self/fd/$2" -ef /run/shiba-station/lock
flock -n "$2"
"""

RADIO_CHECKS = r"""
test ! -e /run/shiba-station/ifindex
port=/sys/bus/platform/devices/13120000.pcie
driver=/sys/bus/platform/drivers/shiba-wlan-host
pci=/sys/bus/pci/devices
param=/sys/module/firmware_class/parameters/path
original=$(cat "$param")
test "$(printf %s "$original" | wc -l)" = 0
printf '%s\n' "$original" | grep -Eq '^/nix/store/[a-z0-9]{32}-firmware/lib/firmware$'
test -d "$original"
contents=$(ls -A "$original")
test -z "$contents"
"""

RADIO_GUARD = RADIO_PREPARE + RADIO_LOCK + RADIO_CHECKS
HELD_RADIO_GUARD = RADIO_PREPARE + HELD_LOCK + RADIO_CHECKS

# A single remote shell owns the link and the temporary firmware path. Each
# file is framed by its 64-byte hex digest, never placed on a command line.
FIRMWARE = r"""fw=$(mktemp -d /run/shiba-fw.XXXXXXXX)
test "$(stat -fc %T "$fw")" = tmpfs
stage() {
    digest=$(dd iflag=fullblock bs=64 count=1 status=none)
    if test "$2" = public; then
        ln -s "@REGDB@/lib/firmware/$1" "$fw/$1"
    else
        dd iflag=fullblock bs="$2" count=1 status=none >"$fw/$1"
        chmod 400 "$fw/$1"
        test "$(stat -c %s "$fw/$1")" = "$2"
    fi
    test "$(sha256sum "$fw/$1" | cut -d' ' -f1)" = "$digest"
}
@STAGE@
test "$(wc -c)" = 0
test "$(cat "$param")" = "$original"
changed=1
printf %s "$fw" >"$param"
test "$(cat "$param")" = "$fw"
@IW@ reg reload >/dev/null
"""

UNBOUND = r"""
test ! -e "$port/driver"
test ! -L "$port/driver"
"""

PROBE = r"""printf 'shiba-wlan-host\n' >"$port/driver_override"
printf '13120000.pcie\n' >/sys/bus/platform/drivers_probe
"""

THAW_BOUND = r"""
test "$(readlink -f "$port/driver")" = "$driver"
test "$(cat "$port/driver_override")" = shiba-wlan-host
test -w "$port/freezer_test"
test -z "$(cat /sys/power/state)"
test "$(cat /sys/power/pm_freeze_timeout)" = 20000
tr ' ' '\n' </proc/cmdline | grep -Fxq systemd.mask=shiba-wifi-boot.service
test "$(dmesg | grep -Fc 'phosh freezer thawed host idle')" = @CYCLE@
test "$(dmesg | grep -Fc 'phosh idle cycle=@CYCLE@ begin')" = 1
test "$(stat -c %u:%a /run/shiba-phosh-thawed)" = 0:700
test -d /run/shiba-phosh-thawed
test ! -L /run/shiba-phosh-thawed
"""

def resume_start(cycle):
    return THAW_BOUND.replace("@CYCLE@", str(cycle)) + "rmdir /run/shiba-phosh-thawed\n"


THAW_START = THAW_BOUND.replace("@CYCLE@", "3") + r"""
test "$(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_thaw_wifi(=|$)')" = shiba.phosh_thaw_wifi=1
"""

RESUME_BOOT = r"""
test "$(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_resume(=|$)')" = shiba.phosh_wifi_resume=1
tr ' ' '\n' </proc/cmdline | grep -Fxq systemd.mask=shiba-wifi-boot.service
"""

CYCLES_BOOT = r"""
test "$(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_cycles(=|$)')" = shiba.phosh_wifi_cycles=1
"""

CALLBACKS_BOOT = r"""
test "$(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_callbacks(=|$)')" = shiba.phosh_callbacks=1
"""

ENDURANCE_BOOT = r"""
test "$(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_endurance(=|$)')" = shiba.phosh_wifi_endurance=1
"""

UNPLUGGED_BOOT = r"""
test "$(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_unplugged(=|$)')" = shiba.phosh_wifi_unplugged=1
"""

TICKS_BOOT = r"""
awk '{
    for (i = 1; i <= NF; i++) {
        if ($i == "--") init_args = 1
        if ($i ~ /^"*nohz(=|$)/ && (init_args || $i !~ /^nohz=@MODE@$/ || ++seen != 1)) exit 1
    }
} END { if (seen != 1) exit 1 }' /proc/cmdline
"""

EXTENDED_LOG = r"""
# The bootloader appends its own buffer request. Verify the allocation
# reported by printk and require that the early boot record survives.
set -o pipefail
dmesg | awk '
    /printk: log buffer data \+ meta data:/ {
        if (++seen != 1 ||
            $0 !~ /^(\[[ ]*[0-9]+\.[0-9]+\] )?printk: log buffer data \+ meta data: 4194304 \+ [0-9]+ = [0-9]+ bytes$/) exit 1
    }
    END { if (seen != 1) exit 1 }'
"""

ACTIVATE = r"""@BINDING@
test -d "$driver"
test -d "$pci"
test -z "$(ls -A "$pci")"
test ! -e /sys/bus/pci/drivers/shiba-wlan-dma
test ! -e /sys/bus/pci/drivers/pcieh
test ! -e /sys/class/net/wlan0
test ! -d /sys/class/ieee80211 || test -z "$(ls -A /sys/class/ieee80211)"
test "$(stat -c %a /sys/kernel/shiba_wifi_activate)" = 200
test -w "$param"
taint=$(cat /proc/sys/kernel/tainted)
test "$taint" = 0 || test "$taint" = 4
started=0
changed=0
fw=
cleanup() {
    rc=$?
    trap - EXIT
    trap '' HUP INT TERM
    if test "$changed" = 1; then
        printf %s "$original" >"$param" || rc=1
        test "$(cat "$param")" = "$original" || rc=1
    fi
    if test -n "$fw"; then
        rm -f -- "$fw"/* || rc=1
        rmdir "$fw" || rc=1
    fi
    if test "$rc" != 0 && test "$started" = 1; then
        printf 'stop\n' >"$port/link" || rc=1
    fi
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
@PROBE@
test "$(readlink -f "$port/driver")" = "$driver"
printf 'start\n' >"$port/link"
started=1
test "$(cat "$port/chip_id")" = 60034398
set -- "$pci"/*
test "$#" = 2
ep=$2
test "$(cat "$ep/vendor" "$ep/device")" = "$(printf '0x14e4\n0x4444')"
for fn in "$@"; do
    test ! -L "$fn/driver"
    test "$(od -An -tx2 -j4 -N2 "$fn/config" | tr -d ' \n')" = 0002
done
test "$(dmesg | grep -Fc 'MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0')" = 1
test "$(awk '/GICv3 +471 +Level/{n++} END {print n+0}' /proc/interrupts)" = 1
@FIRMWARE@
printf 'US\n' >/sys/kernel/shiba_wifi_activate
test "$(dmesg | grep -Fc 'shiba wlan: firmware country verified')" = 1
test "$(dmesg | grep -Fc 'shiba wlan: activation complete')" = 1
test "$(readlink -f "$ep/driver")" = /sys/bus/pci/drivers/pcieh
test "$(ls "$ep/msi_irqs" | wc -l)" = 1
test -e /sys/class/net/wlan0/phy80211
test "$(cat /proc/sys/kernel/tainted)" = "$taint"
"""

DEACTIVATE = r"""
test "$(readlink -f "$port/driver")" = "$driver"
set -- "$pci"/*
test "$#" = 2
test "$(readlink -f "$2/driver")" = /sys/bus/pci/drivers/pcieh
test -e /sys/class/net/wlan0/phy80211
test "$(( $(cat /sys/class/net/wlan0/flags) & 1 ))" = 0
printf 'stop\n' >"$port/link"
test -z "$(ls -A "$pci")"
test ! -e /sys/class/net/wlan0
test "$(dmesg | grep -Fc 'MSI receiver stopped hwirq=471 mapped=0 restored=1')" = 1
"""

THAW_STOP = DEACTIVATE + r"""
test "$(dmesg | grep -Fc 'phosh PCIe stopped after thaw')" = 1
awk '/shiba-wlan-msi/ {exit 1}' /proc/interrupts
"""


def activation_stage(regdb, client):
    if not re.fullmatch(r"/nix/store/[a-z0-9]{32}-wireless-regdb-[0-9.]+", str(regdb)):
        raise ValueError
    commands = [f"stage {name} {size}" for name, size in layout().items()]
    commands.extend(["stage regulatory.db public", "stage regulatory.db.p7s public"])
    script = FIRMWARE.replace("@REGDB@", str(regdb)).replace("@IW@", str(client.with_name("iw")))
    return script.replace("@STAGE@", "\n".join(commands))


def activation_script(regdb, client, *, thaw=False):
    # Only the three-cycle trial has an existing, verified binding.
    script = ACTIVATE.replace("@BINDING@\n", THAW_START if thaw else UNBOUND)
    script = script.replace("@PROBE@\n", "rmdir /run/shiba-phosh-thawed\n" if thaw else PROBE)
    return script.replace("@FIRMWARE@\n", activation_stage(regdb, client))


def activation_frames(args):
    if args.country != "US":
        raise ValueError
    payload = bytearray()
    for content in firmware_files(args.firmware).values():
        payload.extend(hashlib.sha256(content).hexdigest().encode())
        payload.extend(content)
    for name in ("regulatory.db", "regulatory.db.p7s"):
        content = (args.regdb / "lib/firmware" / name).read_bytes()
        payload.extend(hashlib.sha256(content).hexdigest().encode())
    return payload


def activation(args, client, *, thaw=False):
    return activation_script(args.regdb, client, thaw=thaw), activation_frames(args)


def awake_radio(action, args, client, *, resume=False, endurance=False):
    name = Path(__file__).resolve().with_name("shiba-wlan-awake.py")
    operation = runpy.run_path(str(name))["operation"]
    start = action == "awake-start"
    stage = activation_stage(args.regdb, client) if start else ""
    guard = RADIO_GUARD
    if resume and start and args.round == 2:
        # Both locks are held. Consume proof of the last watchdog and
        # storage checks before staging any private files for the restart.
        guard += resume_start(3)
    script = operation(action.removeprefix("awake-"), args.round, guard, stage, endurance=endurance)
    return script, activation_frames(args) if start else b""


def station_python(client):
    interpreter = client.read_bytes().splitlines()[0]
    match = re.fullmatch(rb"#!(/nix/store/[a-z0-9]{32}-python3(?:-minimal)?-[0-9.]+/bin/python3) -IB",
                         interpreter)
    if not match:
        raise ValueError
    return match[1].decode()


def baseline(client, guard, endpoint, invoke):
    worker = Path(__file__).resolve().with_name("shiba-wlan-baseline.py").read_bytes()
    command = guard + f"ulimit -c 0\nexec {station_python(client)} -IB -"
    report = json.loads(invoke(endpoint + [command], worker))
    keys = {f"cpu{cpu}_{name}_ns" for cpu in (0, 4, 8) for name in ("loop", "small", "large")}
    if (not isinstance(report, dict) or set(report) != keys or
            not all(type(n) is int and 0 < n < 2**53 for n in report.values())):
        raise ValueError
    return report


def rejoin_trial(client, guard, endpoint, invoke, action):
    worker = Path(__file__).resolve().with_name("shiba-wlan-rejoin.py").read_bytes()
    trace = "! -e" if action in REJOIN_UNTRACED else "-r"
    command = guard + (
        f'test {trace} /sys/kernel/shiba_wifi_rejoin\n'
        'test -z "$(cat /sys/power/state)"\n'
        'test "$(systemctl show shiba-wifi-boot.service -p LoadState --value)" = masked\n'
        f'ulimit -c 0\nexec {station_python(client)} -IB - {client}')
    command += {"rejoin-early": "", "rejoin-wait": " --joined",
                "rejoin-stop": " --stop", "rejoin-stop-ready": " --stop-ready",
                "stop-timed": " --stop-timed",
                "rejoin-stop-associating": " --stop-associating",
                "rejoin-stop-completed": " --stop-completed",
                "rejoin-stop-pending": " --stop-pending", "rejoin-stop-wait": " --stop-wait",
                "rejoin-stop-sample": " --stop-sample",
                "rejoin-stop-sample-wait": " --stop-sample-wait"}[action]
    report = json.loads(invoke(endpoint + [command], worker))
    stopping = action in REJOIN_STOP
    polling = action not in ("rejoin-stop-ready", "stop-timed")
    keys = {"polls", "elapsed_ms", "issue_us"} if polling else set()
    if action == "rejoin-wait":
        keys.add("join_checks")
    if action in ("rejoin-stop-wait", "rejoin-stop-sample-wait"):
        keys.update(("join_checks", "join_seen"))
    if action in REJOIN_SAMPLE:
        keys.add("supplicant_us")
    if stopping:
        keys.update(("stop_us", "stopped_us"))
    if (not isinstance(report, dict) or report.pop("ok", None) is not True or
            set(report) != keys or
            any(type(n) is not int for n in report.values()) or
            ("join_checks" in keys and not 1 <= report["join_checks"] <= 200) or
            ("join_seen" in keys and not (report["join_seen"] == 1 or
                                         (report["join_seen"] == 0 and report["issue_us"] >= 750_000))) or
            (stopping and not 0 < report["stop_us"] < report["stopped_us"] <= (2**64 - 1) // 1000) or
            (action in REJOIN_SAMPLE and not (
                report["elapsed_ms"] * 1000 < report["supplicant_us"] <= report["stop_us"] and
                report["stop_us"] - report["supplicant_us"] < 1_000_000)) or
            (action in REJOIN_STATE and
             report["issue_us"] > report["stop_us"] - report["supplicant_us"]) or
            (polling and not (1 <= report["polls"] <= 12000 and 0 <= report["elapsed_ms"] < 60000
                              and 0 <= report["issue_us"] < 1_000_000))):
        raise ValueError
    return report


# Verify all five UFS reports between each radio start and numbered thaw. A
# missing report and a duplicate in the next window must not cancel out.
FREEZER_LOG = r"""
set -o pipefail
check_freezes() {
    for disk in sda sdb sdc sdd; do
        dev=/sys/class/block/$disk/device
        test "$(cat "$dev/state")" = running
        test "$(cat "$dev/power/control")" = on
        test "$(cat "$dev/power/runtime_status")" = active
    done
    dmesg | awk -v cycles="$1" '
        /shiba wlan: activation complete/ {
            if (starts != thaws) exit 1
            starts++
        }
        /shiba-ufs: retained/ {
            if ($0 !~ /^(\[[ ]*[0-9]+\.[0-9]+\] )?shiba-ufs: retained device_suspend=1 host_suspend=1 host_resume=1 device_resume=1$/ ||
                starts != retained + 1) exit 1
            retained++
        }
        /shiba-ufs: wlun/ {
            if ($0 !~ /^(\[[ ]*[0-9]+\.[0-9]+\] )?shiba-ufs: wlun drained=1 quiesced=1 pm_only=1 resumed=1 released=1$/ ||
                starts != retained || starts != wlun + 1) exit 1
            wlun++
        }
        /shiba-ufs: queues/ {
            if ($0 !~ /^(\[[ ]*[0-9]+\.[0-9]+\] )?shiba-ufs: queues drained=4 quiesced=4 pm_only=4 resumed=4 released=4$/ ||
                starts != wlun || starts != queues + 1) exit 1
            queues++
        }
        /shiba-ufs: totals/ {
            if ($0 !~ /^(\[[ ]*[0-9]+\.[0-9]+\] )?shiba-ufs: totals scsi=[1-9][0-9]* mgmt=[0-9]+ tm=[0-9]+ uic=[0-9]+$/ ||
                starts != queues || starts != totals + 1) exit 1
            totals++
        }
        /shiba-ufs: frozen/ {
            if ($0 !~ /^(\[[ ]*[0-9]+\.[0-9]+\] )?shiba-ufs: frozen scsi=0 mgmt=0 tm=0 uic=0$/ ||
                starts != totals || starts != quiet + 1) exit 1
            quiet++
        }
        /task freezer cycle=/ {
            thaws++
            if (quiet != thaws || $0 !~ ("task freezer cycle=" thaws " thawed host idle$")) exit 1
        }
        END {
            if (starts != cycles + 1 || retained+0 != cycles || wlun+0 != cycles ||
                queues+0 != cycles || totals+0 != cycles || quiet+0 != cycles || thaws+0 != cycles) exit 1
        }'
}
"""


# A radio lifetime brackets either one or three numbered idle cycles.
# Verify the full prefix before sending inputs and again after rejoin.
PHOSH_LOG = r"""
set -o pipefail
check_freezes() {
    test ! -e /run/shiba-phosh-thawed && test ! -L /run/shiba-phosh-thawed || return 1
    dmesg | awk -v resumed="$1" -v batch=@BATCH@ '
        /shiba wlan: activation complete/ {
            if (++starts != 1 + restart || starts > resumed + 1) exit 1
        }
        /radio cycle=/ && batch == 1 {
            if (++stops != starts || $0 !~ ("radio cycle=" stops " irq=1 drained=1 restored=1$")) exit 1
        }
        /phosh idle cycle=/ {
            if (cycles != thaw || starts != restart + 1 || cycles >= starts * batch ||
                (batch == 1 && stops != starts)) exit 1
            if ($0 !~ ("phosh idle cycle=" ++cycles " begin$")) exit 1
        }
        /shiba-ufs: frozen/ {
            if (++quiet != cycles || $0 !~ /shiba-ufs: frozen scsi=0 mgmt=0 tm=0 uic=0$/) exit 1
        }
        /phosh freezer thawed host idle/ {
            if (++thaw != quiet) exit 1
        }
        /phosh Wi-Fi restart after thaw/ {
            if (++restart != starts || thaw != batch * restart) exit 1
        }
        END {
            if (starts != resumed + 1 || restart+0 != resumed ||
                (batch == 1 && stops+0 != resumed) ||
                thaw+0 != resumed * batch || cycles != thaw || quiet != thaw) exit 1
        }'
}
"""


def standby_mode(action):
    if action == CALLBACKS_UNPLUGGED_POWER:
        return b"unplugged-power"
    if action in (UNPLUGGED, CALLBACKS_UNPLUGGED, METER, METER_LONG, TICKS, DOMAINS, GPU_METER, MAIN_METER):
        return b"unplugged"
    return b"power" if action in ("phosh-power-standby", CALLBACKS_POWER) else b"timer"


def standby_launch(interpreter, base, action):
    # The service needs no live SSH session after the initial handoff.
    # Read the private tail through a FIFO. The root-only directory keeps
    # public scripts, markers, USB status and aggregate timings.
    limit = 7200 if action == ENDURANCE else 1800
    ready_size = len(standby_mode(action)) + 1
    return rf"""
mkfifo -m600 "$dir/input"
trap 'rm -f -- "$dir/input"' EXIT
trap 'exit 1' HUP INT TERM
systemd-run --unit=shiba-standby --quiet --collect --service-type=exec \
    --setenv=PATH=/run/current-system/sw/bin \
    --property=UMask=0077 --property=LimitCORE=0 --property=RuntimeMaxSec={limit}s \
    --property=StandardOutput=null --property=StandardError=null \
    {interpreter} -IB "$dir/worker" {base} {action} </dev/null
timeout 35 bash -c 'cat >"$1"' shiba-input "$dir/input"
for ((i=0; i<200; i++)); do
    if test -s "$dir/ready"; then
        test -f "$dir/ready" && test ! -L "$dir/ready" || exit 1
        test "$(stat -c %s "$dir/ready")" -eq {ready_size}
        head -c {ready_size + 1} "$dir/ready"
        exit 0
    fi
    systemctl is-active --quiet shiba-standby.service
    sleep .1
done
exit 1
"""


def standby_result(client, guard, endpoint, invoke, *, power_allowed, endurance=False, unplugged=False,
                   meter_long=False):
    cycles = ENDURANCE_CYCLES if endurance else 3
    modes = (b"unplugged",) if unplugged else (b"timer",)
    if power_allowed:
        modes += (b"unplugged-power" if unplugged else b"power",)
    # Match the complete file before concatenating it with the timing rows.
    # The two unplugged modes have different lengths.
    ready_limit = max(map(len, modes)) + 1
    ready_check = " || ".join(f'printf "%s\\n" {mode.decode()} | cmp -s - "$dir/ready"' for mode in modes)
    script = guard + PHOSH_LOG.replace("@BATCH@", "1") + rf"""
cycles={cycles}
dir=/run/shiba-standby
test "$(stat -fc %T /run)" = tmpfs
test "$(stat -c %u:%a "$dir")" = 0:700
test ! -e "$dir/input"
test "$(systemctl show --value -p ActiveState shiba-standby.service)" = inactive
test "$(cat /sys/power/pm_freeze_timeout)" = 20000
test ! -e /run/shiba-station/awake-attempt
check_freezes "$cycles"
for file in ready result; do
    test -f "$dir/$file" && test ! -L "$dir/$file" || exit 1
    # A single mode line, then one row of up to 52 bytes per wake.
    size=$(stat -c %s "$dir/$file")
    if test "$file" = ready; then
        test "$size" -le {ready_limit}
        {ready_check} || exit 1
    else
        test "$size" -le "$((52 * cycles))"
    fi
    head -c "$((size + 1))" "$dir/$file"
done
"""
    if unplugged:
        # --collect also unloads failed units. Require the last atomic
        # progress update in addition to the three timing rows.
        script += r"""
test -f "$dir/progress.json" && test ! -L "$dir/progress.json" || exit 1
test "$(stat -c %u:%a "$dir/progress.json")" = 0:600
printf '%s\n' '{"completed": 3, "failed": false, "round": 3, "stage": "complete"}' |
    cmp -s - "$dir/progress.json"
"""
    raw = invoke(endpoint + [script + f"exec {client} status\n"], b"")
    mode, *rows, status = raw.split(b"\n", cycles + 1)
    if mode not in modes or len(rows) != cycles or not status.startswith(b"{"):
        raise ValueError
    report = checked_report(status, "standby-result")
    fields = ("verify_ms", "reload_ms", "guard_ms", "radio_ms", "associate_ms", "ipv4_ms",
              "feed_ms", "headroom_s")
    report.update(power=mode in (b"power", b"unplugged-power"), cycles=[])
    if unplugged:
        report["unplugged"] = True
    for row in rows:
        if not re.fullmatch(rb"(?:0|[1-9][0-9]{0,5})(?: (?:0|[1-9][0-9]{0,5})){7}", row):
            raise ValueError
        cycle = dict(zip(fields, map(int, row.split()), strict=True))
        # The feed timestamp runs from thaw and can overlap radio startup.
        # Only the time blocked at handoff contributes to the phase sum.
        verify = cycle["verify_ms"]
        activation = verify + cycle["reload_ms"] + cycle["guard_ms"]
        feed = cycle["feed_ms"]
        # The long meter always waits for a reload before handing off.
        if meter_long and feed != verify + cycle["reload_ms"]:
            raise ValueError
        minimum = 42 if feed > activation else 35
        if not (verify <= feed <= verify + 36000 and minimum <= cycle["headroom_s"] <= 60):
            raise ValueError
        report["cycles"].append(cycle)
    return report


def freezer_cycle(client, guard, endpoint, invoke, args, data, *, action="freezer-cycle"):
    # Both reactivation and reassociation must work without a second
    # workstation command. Pass only the current trial's inputs, over
    # stdin. Never open B's kernel-bound profile in this USB kernel.
    phosh = action in PHOSH
    single = action in INDIVIDUAL
    detached = action in STANDBY
    endurance = action == ENDURANCE
    cycles = ENDURANCE_CYCLES if endurance else 3
    if action in PHOSH_BATCH + STANDBY and args.round is not None:
        raise ValueError
    number = 1 if action in PHOSH_BATCH + STANDBY else args.round
    if type(number) is not int or not 1 <= number < 8 or args.country != "US":
        raise ValueError
    if single and (number > 3 or (action == "phosh-power-rejoin" and number != 1)):
        raise ValueError
    base = client.parents[1]
    interpreter = station_python(client)
    for program in (base / "bin/shiba-wifi-boot", base / "libexec/shiba-wifi.py",
                    base / "libexec/shiba-wlan-layout.py"):
        guard += (f'test "$(sha256sum {program} | cut -d" " -f1)" = '
                  f'{hashlib.sha256(program.read_bytes()).hexdigest()}\n')
    log = PHOSH_LOG.replace("@BATCH@", "1" if single or detached else "3") if phosh else FREEZER_LOG
    if detached:
        guard += "test ! -e /run/shiba-standby\ntest ! -L /run/shiba-standby\n"
    guard += log + f"""
test ! -e /sys/kernel/shiba_wifi_activate
test -w /sys/kernel/shiba_wifi_awake
test -w /sys/bus/platform/devices/13120000.pcie/freezer_test
state=$(cat /sys/power/state)
test -z "$state"
test "$(cat /sys/power/pm_freeze_timeout)" = 20000
test "$(cat /sys/class/watchdog/watchdog0/timeleft)" -ge 35
test "$(stat -fc %T /run)" = tmpfs
test ! -e /run/shiba-station/awake-attempt
test -f /run/shiba-station/online
check_freezes {number - 1}
"""
    checked_report(invoke(endpoint + [guard + f"exec {client} status"], b""), action)
    folder = Path(__file__).resolve().parent
    awake = runpy.run_path(str(folder / "shiba-wlan-awake.py"))
    stage = activation_stage(args.regdb, client)
    files = {"worker": (folder / "shiba-station-cycle.py").read_bytes()}
    for n in range(1, cycles + 1) if detached else (number,):
        restart = HELD_RADIO_GUARD + (resume_start(n if single or detached else 3) if phosh else "")
        files[f"stop{n}" if detached else "stop"] = awake["operation"](
            "stop", n, HELD_RADIO_GUARD, "", held=True, endurance=endurance).encode()
        files[f"start{n+1}" if detached else "start"] = awake["operation"](
            "start", n + 1, restart, stage, held=True, endurance=endurance).encode()
    if phosh:
        files["freezer"] = (folder / "shiba-phosh-freezer.sh").read_bytes()
    if detached:
        files["keys"] = (folder / "shiba-side-keys.pl").read_bytes()
    # Only the public worker and scripts go to tmpfs.
    # The service reads firmware and profile before stopping the station.
    script = guard + "umask 077\nulimit -c 0\n"
    if detached:
        # Exclusive for this boot, including after an interrupted launch.
        script += 'dir=/run/shiba-standby\nmkdir -m700 "$dir"\n'
    else:
        script += r"""
dir=$(mktemp -d /run/shiba-freezer.XXXXXXXX)
trap 'rm -f -- "$dir/worker" "$dir/start" "$dir/stop" "$dir/freezer" "$dir/timing"; rmdir "$dir"' EXIT
trap 'exit 1' HUP INT TERM
"""
    payload = bytearray()
    for name, content in files.items():
        payload.extend(content)
        script += f"""
dd iflag=fullblock bs={len(content)} count=1 status=none > "$dir/{name}"
test "$(sha256sum "$dir/{name}" | cut -d' ' -f1)" = {hashlib.sha256(content).hexdigest()}
"""
    if detached:
        # SSH receives only the staging commands. The 60 radio scripts
        # for an endurance run travel on stdin with the rest of the files.
        script += standby_launch(interpreter, base, action)
        if len(script.encode()) >= 128 * 1024:
            raise ValueError
    payload.extend(activation_frames(args))
    payload.extend(data())
    if detached:
        raw = invoke(endpoint + [script], payload)
        mode = standby_mode(action)
        if raw != mode + b"\n":
            raise ValueError
        report = {"armed": True, "power": mode in (b"power", b"unplugged-power")}
        if mode in (b"unplugged", b"unplugged-power"):
            report["unplugged"] = True
        return report
    mode = f"{action} {number}" if single else action if phosh else str(number)
    script += rf"""
systemd-run --unit=shiba-freezer-cycle --pipe --wait --quiet --collect --service-type=exec \
    --setenv=PATH=/run/current-system/sw/bin \
    --property=UMask=0077 --property=LimitCORE=0 --property=RuntimeMaxSec={540 if phosh else 270}s \
    {interpreter} -IB "$dir/worker" {base} {mode} >/dev/null 2>&1
test "$(cat /sys/power/pm_freeze_timeout)" = 20000
check_freezes {number}
"""
    if single:
        script += 'cat "$dir/timing"\n'
    raw = invoke(endpoint + [script + f"{client} status\n"], payload)
    if not single:
        return checked_report(raw, action)
    timing, _, status = raw.partition(b"\n")
    fields = timing.split(b" ")
    if len(fields) != 3 or not all(re.fullmatch(rb"0|[1-9][0-9]{0,5}", value) for value in fields):
        raise ValueError
    report = checked_report(status, action)
    report.update(zip(("checks_ms", "radio_ms", "join_ms"), map(int, fields), strict=True))
    return report


def station_cycle(client, guard, endpoint, invoke):
    """Send only the public worker. Use the paired installation on the phone."""
    base = client.parents[1]
    helper = base / "bin/shiba-wifi-boot"
    interpreter = station_python(client)
    for program in (helper, base / "libexec/shiba-wifi.py"):
        guard += (f'test "$(sha256sum {program} | cut -d" " -f1)" = '
                  f'{hashlib.sha256(program.read_bytes()).hexdigest()}\n')
    worker = Path(__file__).resolve().with_name("shiba-station-cycle.py").read_bytes()
    # Start the service independently of SSH. Losing the connection after
    # shutdown must not kill the process responsible for bringing Wi-Fi back.
    script = guard + rf"""
umask 077
ulimit -c 0
test "$(stat -fc %T /run)" = tmpfs
worker=$(mktemp /run/shiba-station-cycle.XXXXXXXX)
trap 'rm -f -- "$worker"' EXIT
trap 'exit 1' HUP INT TERM
cat > "$worker"
test "$(sha256sum "$worker" | cut -d" " -f1)" = {hashlib.sha256(worker).hexdigest()}
systemd-run --unit=shiba-station-cycle --wait --quiet --collect --service-type=exec \
    --property=UMask=0077 --property=LimitCORE=0 --property=RuntimeMaxSec=240s \
    --property=StandardOutput=null --property=StandardError=null \
    {interpreter} -IB "$worker" {base}
{client} status
"""
    return checked_report(invoke(endpoint + [script], worker), "cycle")


def skb_stream(client, guard, endpoint, invoke, config, image, burst):
    # Select the control from the verified kernel, never from a handset reply.
    slab = b"CONFIG_SLUB_DEBUG=y" in config.splitlines()
    cmdline = b'CONFIG_CMDLINE="rdinit=/init' + (b" slab_debug=F,kmalloc-2k" if slab else b"") + b'"'
    if ([x for x in config.splitlines() if x.startswith(b"CONFIG_CMDLINE=")] != [cmdline] or
            b"CONFIG_SLUB_DEBUG_ON=y" in config.splitlines() or
            (b"slab_debug=F,kmalloc-2k" in image) != slab or
            image.count(b"shiba_skb_path\0") != int(not slab) or (burst and slab)):
        raise ValueError
    worker = Path(__file__).resolve().with_name("shiba-wlan-slab.py")
    # The initial sample runs before the PCI host binds and publishes freezer_test.
    guard += """test ! -e /run/shiba-station/awake-attempt
test -w /sys/kernel/shiba_wifi_awake
test ! -e /sys/kernel/shiba_wifi_activate
state=$(cat /sys/power/state)
test -z "$state"
test "$(cat /sys/power/pm_freeze_timeout)" = 20000
test "$(cat /sys/class/watchdog/watchdog0/timeleft)" -ge 30
ulimit -c 0
"""
    command = guard + f"exec {station_python(client)} -IB -" + ("" if slab else " --control")
    if burst:
        command += " --burst"
    raw = invoke(endpoint + [command], worker.read_bytes())
    prefix = b"AF_UNIX depth=32" if burst else b"AF_UNIX"
    header = prefix + b" rounds=4096 sendmsg=8192 bytes=12288000\n"
    if not raw.startswith(header) or (slab and raw != header):
        raise ValueError
    result = {"slab_checks": slab, "sendmsg": 8192, "bytes": 12288000}
    if burst:
        result["depth"] = 32
    if not slab:
        result.update(runpy.run_path(str(worker))["checked_paths"](raw[len(header):]))
    return result


def remote_action(boot, directory, binding, kernel, client, action, data, invoke, *, args=None):
    # 'installed' checks both ends of the USB route, host key, running config,
    # boot ID, unlocked root, watchdog and reboot support.
    if action not in ACTIONS + RADIO + PERSIST or not re.fullmatch(
            r"/nix/store/[a-z0-9]{32}-shiba-station-tools/bin/shiba-station", str(client)):
        raise ValueError
    config = (kernel / "config").read_bytes()
    required = {b"CONFIG_PACKET=y", b"CONFIG_SHIBA_BCM4398=y", b"CONFIG_SHIBA_WLAN_CLIENT=y"}
    if action in WITH_ASSETS:
        required.update({b"CONFIG_CFG80211_REQUIRE_SIGNED_REGDB=y",
                         b"CONFIG_CFG80211_USE_KERNEL_REGDB_KEYS=y"})
    if (not required.issubset(config.splitlines()) or
            b"CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT=y" in config.splitlines()):
        raise ValueError
    awake = b"CONFIG_SHIBA_WLAN_AWAKE_TEST=y" in config.splitlines()
    thaw = b"CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST=y" in config.splitlines()
    resume = b"CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=y" in config.splitlines()
    individual = b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y" in config.splitlines()

    def trial(setting):
        options = [line for line in config.splitlines() if line.startswith(setting)]
        if options and (options != [setting + b"y"] or not individual or
                        b"CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y" not in config.splitlines()):
            raise ValueError
        return bool(options)

    callbacks = trial(b"CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=")
    endurance = trial(b"CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=")
    unplugged = trial(b"CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=")
    meter = trial(b"CONFIG_SHIBA_PHOSH_METER_TEST=")
    meter_long = trial(b"CONFIG_SHIBA_PHOSH_METER_LONG_TEST=")
    ticks = trial(b"CONFIG_SHIBA_PHOSH_TICK_TEST=")
    domains = trial(b"CONFIG_SHIBA_PHOSH_DOMAIN_TEST=")
    gpu_meter = trial(b"CONFIG_SHIBA_PHOSH_GPU_METER_TEST=")
    main_meter = trial(b"CONFIG_SHIBA_PHOSH_MAIN_METER_TEST=")
    rates = trial(b"CONFIG_SHIBA_PHOSH_RATE_TEST=")
    wfi = trial(b"CONFIG_SHIBA_PHOSH_WFI_TEST=")
    if sum((gpu_meter, main_meter, rates, wfi)) > int(domains) or (domains and not ticks):
        raise ValueError
    if ticks:
        lines = config.splitlines()
        if (not meter_long or not trial(b"CONFIG_NO_HZ_IDLE=") or not trial(b"CONFIG_NO_HZ_COMMON=")
                or not trial(b"CONFIG_TICK_ONESHOT=")
                or [line for line in lines if line.startswith(b"CONFIG_HZ=")] != [b"CONFIG_HZ=250"]
                or any(line.startswith((b"CONFIG_HZ_PERIODIC=", b"CONFIG_NO_HZ_FULL=")) for line in lines)):
            raise ValueError
    if meter_long and not meter:
        raise ValueError
    if meter and not (unplugged and callbacks and trial(b"CONFIG_SHIBA_MAX77759_AUTO=")
                      and trial(b"CONFIG_SHIBA_MAX77759_GAUGE=") and trial(b"CONFIG_BATTERY_MAX17042=")):
        raise ValueError
    if endurance and (callbacks or unplugged):
        raise ValueError
    if endurance or unplugged:
        shifts = [line for line in config.splitlines() if line.startswith(b"CONFIG_LOG_BUF_SHIFT=")]
        if shifts != [b"CONFIG_LOG_BUF_SHIFT=22"]:
            raise ValueError
    if not endurance and (action == ENDURANCE or (action in AWAKE and args.round == ENDURANCE_CYCLES + 1)):
        raise ValueError
    if (individual and not resume) or (action in RESULT and (not individual or args.round is not None)):
        raise ValueError
    if action in PHOSH + RESULT and (not resume or b"CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y" not in config.splitlines()):
        raise ValueError
    if resume:
        cycle_modes = PHOSH_BATCH
        rounds = (1, 2)
        if endurance:
            cycle_modes = (ENDURANCE,) + RESULT
            rounds = (1,) if action == "awake-start" else (1, ENDURANCE_CYCLES + 1)
        elif unplugged or callbacks:
            if gpu_meter or main_meter:
                cycle_modes = (GPU_METER if gpu_meter else MAIN_METER,) + RESULT
            elif ticks:
                cycle_modes = (DOMAINS if domains else TICKS,) + RESULT
            elif meter:
                cycle_modes = (METER_LONG if meter_long else METER,) + RESULT
            elif unplugged and callbacks:
                cycle_modes = (CALLBACKS_UNPLUGGED, CALLBACKS_UNPLUGGED_POWER) + RESULT
            elif unplugged:
                cycle_modes = (UNPLUGGED,) + RESULT
            else:
                cycle_modes = (CALLBACKS, CALLBACKS_POWER) + RESULT
            rounds = (1,) if action == "awake-start" else (1, 4)
        elif individual:
            cycle_modes = INDIVIDUAL + STANDBY_SHORT + RESULT
            rounds = (1,) if action == "awake-start" else (1, 2, 3, 4)
        required = {b"CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=y", b"CONFIG_SHIBA_PHOSH_FREEZER_TEST=y",
                    b"CONFIG_PM_SLEEP=y", b"CONFIG_FW_CACHE=y", b"CONFIG_SHIBA_WLAN_MSI=y"}
        denied = {b"CONFIG_SUSPEND=y", b"CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=y",
                  b"CONFIG_SHIBA_WLAN_FREEZER_TEST=y"}
        if (not awake or not required.issubset(config.splitlines()) or denied.intersection(config.splitlines())
                or action not in AWAKE + START + cycle_modes + ("status", "traffic", "reconnect", "stop")
                or (action in AWAKE and args.round not in rounds)):
            raise ValueError
    elif awake and b"CONFIG_PM_SLEEP=y" in config.splitlines():
        raise ValueError
    if thaw or action in THAW:
        if not thaw or awake or action not in THAW + START + ("status", "traffic", "reconnect", "stop"):
            raise ValueError
        required = {b"CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=y", b"CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=y",
                    b"CONFIG_SHIBA_PHOSH_FREEZER_TEST=y", b"CONFIG_PM_SLEEP=y"}
        if not required.issubset(config.splitlines()) or b"CONFIG_SUSPEND=y" in config.splitlines():
            raise ValueError
    freezer = action in ("freezer-cycle", "skb-stream", "skb-burst")
    if freezer:
        required = {b"CONFIG_SHIBA_WLAN_FREEZER_TEST=y", b"CONFIG_FREEZER=y"}
        denied = {b"CONFIG_SUSPEND=y", b"CONFIG_HIBERNATION=y", b"CONFIG_PM_SLEEP=y"}
        if not awake or not required.issubset(config.splitlines()) or denied.intersection(config.splitlines()):
            raise ValueError
    elif action in AWAKE:
        if not awake or b"CONFIG_SUSPEND=y" in config.splitlines():
            raise ValueError
    elif awake and (action in PERSIST + RADIO or action == "cycle"):
        # The temporary profile must never own the installed boot service.
        raise ValueError
    binding = dict(binding, config_sha256=hashlib.sha256(config).hexdigest())
    if not re.fullmatch(r"[0-9]+-[0-9]+(?:\.[0-9]+)*", binding["usb_port"]):
        raise ValueError
    current = boot["installed"](directory, binding, boot["run"])
    if not current or not re.fullmatch(r"[0-9a-f-]{36}", current):
        raise ValueError
    guard = (f'set -eu\ntest "$(cat /proc/sys/kernel/random/boot_id)" = {current}\n'
             f'test "$(sha256sum {client} | cut -d" " -f1)" = '
             f'{hashlib.sha256(client.read_bytes()).hexdigest()}\n')
    if resume:
        guard += RESUME_BOOT
        if individual:
            guard += CYCLES_BOOT
        else:
            guard += r"""if tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_cycles(=|$)' >/dev/null; then exit 1; fi
"""
        if callbacks:
            guard += CALLBACKS_BOOT
        else:
            guard += r"""if tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_callbacks(=|$)' >/dev/null; then exit 1; fi
"""
        if endurance:
            guard += ENDURANCE_BOOT
        else:
            guard += r"""if tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_endurance(=|$)' >/dev/null; then exit 1; fi
"""
        if unplugged:
            guard += UNPLUGGED_BOOT
        else:
            guard += r"""if tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_unplugged(=|$)' >/dev/null; then exit 1; fi
"""
        if endurance or unplugged:
            guard += EXTENDED_LOG
        if ticks:
            guard += TICKS_BOOT.replace("@MODE@", "on" if domains else "(on|off)")
    if action in START:
        if awake:
            guard += 'test ! -e /run/shiba-station/awake-attempt\n'
        guard += ('test -e /sys/class/net/wlan0/phy80211\n'
                  'test -d /sys/bus/pci/drivers/pcieh\n')
    endpoint = boot["installed_ssh"](directory)
    notes = invoke(endpoint + [guard + "cat /sys/kernel/notes"], b"")
    image = (kernel / "Image").read_bytes()
    if len(notes) != 84 or image.count(notes) != 1:
        raise ValueError
    if thaw and image.count(b"phosh Wi-Fi client accepted after thaw\n") != 1:
        raise ValueError
    if image.count(b"phosh Wi-Fi restart after thaw\n") != int(resume):
        raise ValueError
    if (image.count(b"shiba-callbacks: pmu=") != int(callbacks) or
            (callbacks and b"shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4\n" not in image)):
        raise ValueError
    # Timer-only callback images have the same config and boot flags.
    power_markers = image.count(b"freeze-1-power\0") if callbacks else 0
    if (power_markers > 1 or (meter and power_markers) or image.count(b"shiba-meter: phase=") != int(meter) or
            image.count(b"shiba-cl0: pre-thaw left=%u") != int(meter_long) or
            image.count(b"shiba-dpm: tickless=%u arch_timer_irqs=") != int(ticks) or
            image.count(b"shiba-dpm: domains=") != int(domains) or
            (domains and b"shiba-dpm: domains=%02x,%02x,%02x,%02x,%02x\n" not in image) or
            image.count(b"shiba-dpm: gpu_meter=") != int(gpu_meter) or
            (gpu_meter and b"shiba-dpm: gpu_meter=%llu,%u,%llu,%llu,%llu\n" not in image) or
            image.count(b"shiba-dpm: main_meter=") != int(main_meter) or
            (main_meter and b"shiba-dpm: main_meter=%llu,%u,%llu,%llu,%llu,%llu\n" not in image) or
            image.count(b"shiba_rate_samples\0") != int(rates) or
            image.count(b"shiba_wfi_samples\0") != int(wfi)):
        raise ValueError
    if action in REJOIN:
        markers = 0 if action in REJOIN_UNTRACED else 1
        if (awake or b"CONFIG_SUSPEND=y" in config.splitlines() or
                image.count(b"shiba_wifi_rejoin\0") != markers):
            raise ValueError
        return rejoin_trial(client, guard, endpoint, invoke, action)
    if action in AWAKE + PHOSH + RESULT or freezer:
        pktid = b"shiba wlan: pktid map=%s posted=%u returned=%u reclaimed=%u errors=%u\n"
        if image.count(b"shiba wlan: pktid ") != 1 or pktid not in image:
            raise ValueError
        batch = b"shiba wlan: rx batch mapped=%u empty=%u tail=%u\n"
        if image.count(b"shiba wlan: rx batch ") != 1 or batch not in image:
            raise ValueError
        drain = (b"shiba wlan: packet drain refs=%d packets=%d pool=%u pending=%u "
                 b"maps=%lld unmaps=%lld tx_bytes=%lld bidir_bytes=%lld errors=%d\n")
        if image.count(b"shiba wlan: packet drain ") != 1 or drain not in image:
            raise ValueError
    if action in PHOSH + RESULT:
        if b"shiba-ufs: frozen scsi=%llu mgmt=%llu tm=%llu uic=%llu" not in image:
            raise ValueError
        if action in (CALLBACKS_POWER, CALLBACKS_UNPLUGGED_POWER) and power_markers != 1:
            raise ValueError
        if action in RESULT:
            power_allowed = power_markers == 1 if callbacks else not (unplugged or endurance)
            return standby_result(client, guard, endpoint, invoke, power_allowed=power_allowed,
                                  endurance=endurance, unplugged=unplugged, meter_long=meter_long)
        return freezer_cycle(client, guard, endpoint, invoke, args, data, action=action)
    if freezer:
        if (image.count(b"shiba-ufs: retained") != 1 or
                b"shiba-ufs: retained device_suspend=1 host_suspend=1 host_resume=1 device_resume=1\n" not in image or
                image.count(b"shiba-ufs: wlun") != 1 or
                b"shiba-ufs: wlun drained=1 quiesced=1 pm_only=1 resumed=1 released=1\n" not in image or
                image.count(b"shiba-ufs: queues ") != 1 or
                b"shiba-ufs: queues drained=4 quiesced=4 pm_only=4 resumed=4 released=4\n" not in image or
                b"shiba-ufs: frozen scsi=%llu mgmt=%llu tm=%llu uic=%llu" not in image):
            raise ValueError
        if action in ("skb-stream", "skb-burst"):
            return skb_stream(client, guard, endpoint, invoke, config, image, action == "skb-burst")
        return freezer_cycle(client, guard, endpoint, invoke, args, data)
    if action == "baseline":
        return baseline(client, guard, endpoint, invoke)
    if action == "cycle":
        return station_cycle(client, guard, endpoint, invoke)
    if action in PERSIST:
        helper = client.with_name("shiba-wifi-boot")
        guard += (f'test "$(sha256sum {helper} | cut -d" " -f1)" = '
                  f'{hashlib.sha256(helper.read_bytes()).hexdigest()}\n')
        payload = b""
        if action == "provision":
            _, frames = activation(args, client)
            # The device verifies the complete frame layout and both public
            # regulatory files before publishing any persistent configuration.
            if invoke(endpoint + [guard + f"exec {helper} check"], b""):
                raise ValueError
            payload = frames + data()
        if invoke(endpoint + [guard + f"exec {helper} {action}"], payload):
            raise ValueError
        return {"provisioned": action == "provision"}
    if action in RADIO:
        status = checked_report(invoke(endpoint + [guard + f"exec {client} status"], b""))
        if any(status.values()):
            raise ValueError
        if action in AWAKE:
            script, payload = awake_radio(action, args, client, resume=resume, endurance=endurance)
        else:
            if action in ("activate", "thaw-start"):
                script, payload = activation(args, client, thaw=thaw)
            else:
                script, payload = (THAW_STOP if thaw else DEACTIVATE), b""
            script = RADIO_GUARD + script
        if invoke(endpoint + [guard + script], payload):
            raise ValueError
        return {"activated": action in ("activate", "awake-start", "thaw-start")}
    command = guard + f"exec {client} {action}"
    return checked_report(invoke(endpoint + [command], data()), action)


def relay(args):
    directory = Path.home() / ".local/share/pixel8-shiba-usb/development-root-1"
    private(directory, 0o700, True)
    for name in ("binding.json", "installed-known-hosts"):
        private(directory / name, 0o400)
    binding = json.loads((directory / "binding.json").read_bytes())
    # The boot verifier imports two sibling modules. Resolve them beside
    # this file even with Python's isolated mode or a symlinked command.
    tools = Path(__file__).resolve().parent
    sys.path.insert(0, str(tools))
    try:
        boot = runpy.run_path(str(tools / "shiba-boot.py"))
    finally:
        sys.path.pop(0)

    def data():
        if args.operation in START + PHOSH + ("provision", "freezer-cycle"):
            path = profile(Path.home())
            private(path, 0o600)
            return credential("decrypt", path.read_bytes())
        if args.operation == "traffic":
            return str(ipaddress.IPv4Address(sys.stdin.buffer.readline(32).strip().decode())).encode()
        return b""

    def invoke(argv, payload):
        timeout = 300 if args.operation in ("cycle", "freezer-cycle") + REJOIN else 120
        if args.operation in PHOSH:
            timeout = 585
        result = subprocess.run(argv, input=payload, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=timeout)
        if result.returncode:
            raise ValueError
        return result.stdout

    return remote_action(boot, directory, binding, args.kernel,
                         args.tools / "bin/shiba-station", args.operation, data, invoke, args=args)


def paired_paths(args, directory):
    """Use explicit inputs or one private, paired set. Never mix them."""
    activating = args.operation in WITH_ASSETS
    if bool(args.country) != activating:
        raise ValueError
    paths = (args.kernel, args.tools, args.firmware, args.regdb)
    if any(paths):
        if not (args.kernel and args.tools and bool(args.firmware) == activating
                and bool(args.regdb) == activating):
            raise ValueError
        return
    # A clean USB trial has no recorder to distinguish it from a paired
    # kernel. Require the operator to select the tested image explicitly.
    if args.operation in REJOIN_UNTRACED + PHOSH + RESULT or getattr(args, "round", None) == ENDURANCE_CYCLES + 1:
        raise ValueError
    private(directory.parent, 0o700, True)
    private(directory, 0o700, True)
    args.kernel = (directory / "kernel").resolve(strict=True)
    args.tools = (directory / "tools").resolve(strict=True)
    if activating:
        args.firmware = directory / "firmware"
        args.regdb = (directory / "regdb").resolve(strict=True)


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    add = commands.add_parser("save", help="save one WPA2 Personal profile for testing")
    add.add_argument("--wpa3", action="store_true", help="require WPA3 Personal instead")
    commands.add_parser("status", help="check for the saved file without decrypting it")
    commands.add_parser("forget", help="remove the saved copy on this workstation")
    remote = commands.add_parser(
        "run", help="operate the station on a verified USB boot",
        description="Uses wlan-client-1 by default. Override all paths together. "
                    "Activation and persistent provisioning require --country US.")
    remote.add_argument("operation", choices=ACTIONS + RADIO + PERSIST)
    remote.add_argument("--round", type=int, choices=(*range(1, 9), ENDURANCE_CYCLES + 1),
                        help="radio lifetime for awake-start, awake-stop, freezer-cycle or a single Phosh rejoin")
    remote.add_argument("--kernel", type=Path, help="tested kernel output")
    remote.add_argument("--tools", type=Path, help="shiba-station Nix output")
    remote.add_argument("--country", choices=["US"], help="activate only in the US")
    remote.add_argument("--firmware", type=Path, help="private 4398-d0-na directory")
    remote.add_argument("--regdb", type=Path, help="uncompressed wireless-regdb Nix output")
    args = parser.parse_args()
    if args.action == "run":
        if (args.operation in WITH_ASSETS) != bool(args.country):
            parser.error("Use --country US only for operations that load firmware.")
        if (args.operation in AWAKE + INDIVIDUAL + ("freezer-cycle",)) != (args.round is not None):
            parser.error("Use --round for awake-start, awake-stop, freezer-cycle or a single Phosh rejoin.")
        if args.operation == "freezer-cycle" and args.round == 8:
            parser.error("No restart remains after round 8.")
        if args.round == ENDURANCE_CYCLES + 1 and args.operation != "awake-stop":
            parser.error("The last endurance round is only for awake-stop.")
        try:
            paired_paths(args, Path.home() / ".local/share/pixel8-shiba-usb/wlan-client-1")
            result = relay(args)
        except Exception:
            sys.exit("Wi-Fi test refused or failed. Check the USB boot and radio state.")
        print(json.dumps(result, sort_keys=True))
        return
    if args.action == "save":
        enroll(args.wpa3)
        return
    try:
        path = profile(Path.home())
        private(path, 0o600)
    except FileNotFoundError:
        print("No saved Wi-Fi test profile.")
        return
    if args.action == "forget":
        path.unlink()
        print("Removed the workstation copy. The Pixel keeps its session and any provisioned profile.")
    else:
        print("A private Wi-Fi test profile is present.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        sys.exit("Wi-Fi input cancelled.")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        sys.exit("Could not process the private Wi-Fi profile.")
    except ValueError as error:
        sys.exit(str(error))
