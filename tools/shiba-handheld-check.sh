#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Run on the installed handset after the wired handheld boot. Read-only.
set -eu

fail() {
    printf 'handheld check failed at %s\n' "$1" >&2
    exit 1
}

release=7.3.0-rc7-shiba-mobile-root1
if [ "${1-}" = --stable ]; then
    release=7.3.11-shiba-mobile-root1
    shift
fi
[ "$#" -le 1 ] || fail 'usage: shiba-handheld-check.sh [--stable] [expected-system-path]'
trial=$(tr ' ' '\n' </proc/cmdline | grep '^shiba_trial=') || fail 'trial'
case "$trial" in
    shiba_trial=handheld-1) ;;
    shiba_trial=handheld-2|shiba_trial=slot-maintenance-1|shiba_trial=keymint-info-1|shiba_trial=keymint-test-1|shiba_trial=usb-reconnect-[12])
        [ ! -e /proc/device-tree/chosen/framebuffer ] || fail 'unexpected DT framebuffer'
        [ -d /sys/bus/platform/devices/simple-framebuffer ] || fail 'stock-tree framebuffer'
        ;;
    *) fail 'trial' ;;
esac
[ "$(uname -r)" = "$release" ] || fail 'kernel release'
[ "$(cat /proc/1/comm)" = systemd ] || fail 'PID 1'
[ "$(findmnt -rn -o SOURCE,FSTYPE /)" = '/dev/mapper/mobile-root ext4' ] || fail 'root'
findmnt -rn -O rw / >/dev/null || fail 'writable root'

disk=$(basename "$(readlink -f /dev/mapper/mobile-root)")
dm=/sys/class/block/$disk
grep -q '^CRYPT-LUKS2-' "$dm/dm/uuid" || fail 'LUKS2'
[ "$(cat "$dm/dm/name")" = mobile-root ] || fail 'mapping name'
[ "$(readlink -f /dev/disk/by-partlabel/nixos-root)" = /dev/sda35 ] || fail 'label'
expected_generation=${1-}
set -- "$dm"/slaves/*
[ "$#" = 1 ] && [ -e "$1" ] && [ "$1" = "$dm/slaves/sda35" ] || fail 'physical backing'
generation=$(readlink -e /run/current-system) || fail 'installed generation'
[ -z "$expected_generation" ] || [ "$generation" = "$expected_generation" ] || fail 'unexpected generation'
printf 'LUKS2 on sda35, ext4 read-write, generation %s\n' "$generation"

[ -c /dev/dri/card0 ] || fail 'DRM device'
grep -Fxq 1080x2400 /sys/class/drm/card*-*/modes || fail 'display mode'
grep -iq goodix /sys/class/input/event*/device/name || fail 'touchscreen'
panel=/sys/class/backlight/shoreline
actual=$(cat "$panel/actual_brightness") || fail 'panel readback'
[ "$actual" -eq "$(cat "$panel/brightness")" ] &&
    [ "$actual" -le "$(cat "$panel/max_brightness")" ] || fail 'panel brightness'
printf '1080x2400, Goodix, Shoreline brightness %s\n' "$actual"

[ "$(cat /sys/class/udc/11210000.usb/state)" = configured ] || fail 'USB gadget'
[ "$(cat /sys/class/watchdog/watchdog0/state)" = active ] || fail 'watchdog'
[ "$(timeout 45 systemctl is-system-running --wait)" = running ] || fail 'systemd'
printf 'USB configured, watchdog active, systemd running\n'
