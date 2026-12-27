#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise a bounded Wi-Fi hardware restart on the awake handheld test kernel."""

# Take the provisioning and station locks in the same order as the boot
# helper. An attempt marker prevents a retry after an interrupted
# operation. It lives on tmpfs and disappears on the recovery reboot.
PREPARE = r"""
set -eu
set -o pipefail
umask 077
radio=/sys/kernel/shiba_wifi_awake
test ! -e /sys/kernel/shiba_wifi_activate
test "$(stat -c %a "$radio")" = 200
test "$(stat -fc %T /run)" = tmpfs
state=/run/shiba-station
test -e "$state" || mkdir -m 700 "$state"
test ! -L "$state"
test -d "$state"
test "$(stat -c %u:%a "$state")" = 0:700
"""

PROVISION_LOCK = r"""
exec 8>>"$state/provision.lock"
flock -n 8
"""

HELD_PROVISION = r"""
test "/proc/self/fd/$1" -ef "$state/provision.lock"
flock -n "$1"
"""

CHECKS = r"""
for unit in shiba-wifi-boot shiba-station shiba-station-cycle; do
    test "$(systemctl show --value -p ActiveState "$unit.service")" = inactive
done
for file in profile online routing control/wlan0; do
    test ! -e "$state/$file"
done
test ! -e /run/wpa_supplicant/wlan0
test -d "$driver"
test -d "$pci"
test ! -e /sys/bus/pci/drivers/shiba-wlan-dma
taint=$(cat /proc/sys/kernel/tainted)
test "$taint" = 0 || test "$taint" = 4
previous=$((number - 1))
attempt=$state/awake-attempt

# Require an exact accounting of both the activation and explicit client
# release, independent of the kernel's completed link stop count.
verify_log() {
    dmesg | awk -v starts="$1" -v stops="$2" '
        /MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0/ { ready++ }
        /shiba wlan: firmware country verified/ { country++ }
        /shiba wlan: activation complete/ { active++ }
        /shiba wlan: radio released/ { released++ }
        /MSI receiver stopped hwirq=471 mapped=0 restored=1/ { off++ }
        /radio cycle=[0-9]+ irq=1 drained=1 restored=1/ {
            drained++
            if (!index($0, "radio cycle=" drained " irq=1 drained=1 restored=1")) exit 1
        }
        END {
            if (ready+0 != starts || country+0 != starts || active+0 != starts ||
                released+0 != stops || off+0 != stops || drained+0 != stops) exit 1
        }'
}

devices() {
    set -- "$pci"/*
    test "$#" = 2
    bridge=$1
    ep=$2
    test "$(cat "$bridge/vendor" "$bridge/device")" = "$(printf '0x144d\n0xa5a5')"
    test "$(cat "$ep/vendor" "$ep/device")" = "$(printf '0x14e4\n0x4444')"
    test ! -L "$bridge/driver"
    test "$(awk '/GICv3 +471 +Level/{n++} END {print n+0}' /proc/interrupts)" = 1
}

no_radio() {
    test ! -e /sys/class/net/wlan0
    test ! -e /sys/class/net/aware_nmi0
    test ! -e /sys/bus/pci/drivers/pcieh
    test -d /sys/class/ieee80211
    test -z "$(ls -A /sys/class/ieee80211)"
}

detached() {
    devices
    no_radio
    test ! -L "$ep/driver"
    test ! -d "$ep/msi_irqs" || test -z "$(ls -A "$ep/msi_irqs")"
    for fn in "$bridge" "$ep"; do
        test "$(od -An -tx2 -j4 -N2 "$fn/config" | tr -d ' \n')" = 0002
    done
}

station_down() {
    devices
    test "$(readlink -f "$ep/driver")" = /sys/bus/pci/drivers/pcieh
    test "$(ls "$ep/msi_irqs" | wc -l)" = 1
    test -e /sys/class/net/wlan0/phy80211
    flags=$(cat /sys/class/net/wlan0/flags)
    test -n "$flags"
    test "$((flags & 1))" = 0
}
"""

START = r"""
verify_log "$previous" "$previous"
no_radio
test -z "$(ls -A "$pci")"
test -w "$param"
if test "$number" = 1; then
    test ! -L "$port/driver"
else
    test "$(readlink -f "$port/driver")" = "$driver"
    test "$(cat "$port/ram_idle")" = "$previous"
fi
started=0
activated=0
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
    if test "$rc" = 0; then
        rmdir "$attempt" || rc=1
    elif test "$started" = 1; then
        if test "$activated" = 1; then
            printf 'stop\n' >"$radio" || exit 1
        fi
        printf 'stop\n' >"$port/link" || rc=1
    fi
    exit "$rc"
}
mkdir "$attempt"
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
@FIRMWARE@
if test "$number" = 1; then
    printf 'shiba-wlan-host\n' >"$port/driver_override"
    printf '13120000.pcie\n' >/sys/bus/platform/drivers_probe
    test "$(readlink -f "$port/driver")" = "$driver"
    printf 'start\n' >"$port/link"
else
    printf 'restart\n' >"$port/link"
fi
started=1
test "$(cat "$port/chip_id")" = 60034398
detached
printf 'US\n' >"$radio"
activated=1
station_down
verify_log "$number" "$previous"
test "$(cat /proc/sys/kernel/tainted)" = "$taint"
"""

STOP = r"""
test "$(readlink -f "$port/driver")" = "$driver"
verify_log "$number" "$previous"
station_down
mkdir "$attempt"
printf 'stop\n' >"$radio"
detached
printf 'stop\n' >"$port/link"
test -z "$(ls -A "$pci")"
test "$(cat "$port/ram_idle")" = "$number"
verify_log "$number" "$number"
test "$(cat /proc/sys/kernel/tainted)" = "$taint"
rmdir "$attempt"
"""


def operation(action, number, guard, stage, *, held=False):
    """Use the ordinary USB activation frames only when starting a radio."""
    if action not in ("start", "stop") or type(number) is not int or not 1 <= number <= 8:
        raise ValueError
    if (action == "start") != bool(stage):
        raise ValueError
    script = PREPARE + (HELD_PROVISION if held else PROVISION_LOCK) + guard + f"number={number}\n" + CHECKS
    if action == "stop":
        return script + STOP
    return script + START.replace("@FIRMWARE@\n", stage)
