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

# Pair each packet drain with its own activation and explicit release.
# The last round may still be active when checking before a stop.
verify_log() {
    dmesg | awk -v starts="$1" -v stops="$2" '
        function step(before, after) {
            if (phase != before) exit 1
            phase = after
        }
        # Keep the equals sign so large counters compare as exact strings.
        function value(field) { return substr(field, index(field, "=")) }
        function u32(field, n) {
            n = substr(field, index(field, "=") + 1) + 0
            if (n > 4294967295) exit 1
            return n
        }
        BEGIN { phase = "idle" }
        /MSI receiver ready hwirq=471 target=60ffe000 domains=4 masked=1 mapped=0$/ {
            step("idle", "ready")
        }
        /shiba wlan: firmware country verified$/ { step("ready", "country") }
        /shiba wlan: activation complete$/ { step("country", "active") }
        /shiba wlan: rx batch/ {
            step("ctrl", "batch")
            sub(/^\[[ ]*[0-9]+\.[0-9]+\] /, "")
            if ($0 !~ /^shiba wlan: rx batch mapped=[1-9][0-9]* empty=(0|[1-9][0-9]*) tail=(0|[1-9][0-9]*)$/) exit 1
            mapped = u32($5)
            empty = u32($6)
            tail = u32($7)
            used = mapped - empty - tail
            if (used < 0 || (tail && !used)) exit 1
        }
        /shiba wlan: pktid/ {
            sub(/^\[[ ]*[0-9]+\.[0-9]+\] /, "")
            # Stopping before the station joins can leave TX unused.
            if ($0 !~ /^shiba wlan: pktid map=(ctrl|rx|tx) posted=(0|[1-9][0-9]*) returned=(0|[1-9][0-9]*) reclaimed=(0|[1-9][0-9]*) errors=0$/ ||
                ($4 != "map=tx" && $5 == "posted=0") ||
                u32($5) != u32($6) + u32($7)) exit 1
            if ($4 == "map=ctrl") step("active", "ctrl")
            else if ($4 == "map=rx") {
                step("batch", "rx")
                # A failed two-buffer aggregate can return its first ID.
                # Both buffers go to the same cleanup group.
                rollback = u32($5) - used
                if (rollback < 0 || rollback > u32($6) ||
                    rollback > int(empty / 2) + int(tail / 2)) exit 1
            } else step("rx", "tx")
        }
        /shiba wlan: packet drain/ {
            step("tx", "drained")
            sub(/^\[[ ]*[0-9]+\.[0-9]+\] /, "")
            # packets is the signed DHD accounting sample, independent of pool.
            if ($0 !~ /^shiba wlan: packet drain refs=1 packets=(0|-?[1-9][0-9]*) pool=(0|[1-9][0-9]*) pending=0 maps=[1-9][0-9]* unmaps=[1-9][0-9]* tx_bytes=0 bidir_bytes=0 errors=0$/ ||
                value($9) != value($10)) exit 1
        }
        /shiba wlan: radio released$/ { step("drained", "released") }
        /MSI receiver stopped hwirq=471 mapped=0 restored=1$/ { step("released", "off") }
        /radio cycle=/ {
            step("off", "idle")
            drained++
            if ($0 !~ ("radio cycle=" drained " irq=1 drained=1 restored=1$")) exit 1
        }
        END {
            if (drained+0 != stops || (phase != "idle" && phase != "active") ||
                starts != stops + (phase == "active")) exit 1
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


def operation(action, number, guard, stage, *, held=False, endurance=False):
    """Use the ordinary USB activation frames only when starting a radio."""
    if type(endurance) is not bool or action not in ("start", "stop"):
        raise ValueError
    if type(number) is not int or not 1 <= number <= (31 if endurance else 8):
        raise ValueError
    if (action == "start") != bool(stage):
        raise ValueError
    script = PREPARE + (HELD_PROVISION if held else PROVISION_LOCK) + guard + f"number={number}\n" + CHECKS
    if action == "stop":
        return script + STOP
    return script + START.replace("@FIRMWARE@\n", stage)
