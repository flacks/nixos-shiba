#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# The automatic image invokes early before unlock. Other modes use installed SSH.
set -eu

fail() {
    printf 'Shiba USB check failed at %s\n' "$1" >&2
    exit 1
}

[ "$#" = 1 ] || fail 'usage: early | probe | arm | check'
trial=$(tr ' ' '\n' </proc/cmdline | grep '^shiba_trial=') || fail 'trial'
[ "$(uname -r)" = 7.3.0-rc7-shiba-mobile-root1 ] || fail 'kernel release'
[ "$(cat /sys/class/watchdog/watchdog0/state)" = active ] || fail 'watchdog'
udc=/sys/class/udc/11210000.usb
case "$1" in
    early)
        [ "$trial" = shiba_trial=usb-reconnect-2 ] || fail 'trial'
        [ -s /run/stage1-sshd/pid ] && [ ! -e /dev/mapper/mobile-root ] &&
            [ ! -e /sys/class/block/dm-0 ] || fail 'locked stage 1'
        # Give a newly enumerated RNDIS host a bounded window to raise carrier.
        tries=0
        while [ "$(cat /sys/class/net/usb0/carrier)" != 1 ]; do
            [ "$(cat "$udc/state")" != 'not attached' ] || fail 'no host'
            [ "$tries" -lt 20 ] || fail 'carrier timeout'
            tries=$((tries + 1))
            sleep 0.1
        done
        ;;
    probe|arm|check)
        case "$trial" in shiba_trial=usb-reconnect-[12]) ;; *) fail 'trial' ;; esac
        [ "$(findmnt -rn -o SOURCE,FSTYPE /)" = '/dev/mapper/mobile-root ext4' ] || fail 'root'
        ;;
    *) fail 'mode' ;;
esac
[ "$(cat /sys/class/net/usb0/carrier)" = 1 ] || fail 'carrier'
[ "$(cat "$udc/state")" = configured ] || fail 'USB gadget'
[ "$(cat "$udc/current_speed")" = high-speed ] || fail 'USB speed'
bus=/sys/bus/i2c/devices/i2c-20
tc=/sys/bus/i2c/devices/20-0025
[ "$(cat "$bus/name")" = zuma-hsi2c-adapter-only ] || fail 'HSI2C11'
if { [ "$1" = probe ] || [ "$1" = early ]; } && [ ! -e "$tc" ]; then
    printf '%s\n' 'shiba-tcpm 0x25' >"$bus/new_device"
fi
[ "$(cat "$tc/name")" = shiba-tcpm ] && [ -r "$tc/link" ] || fail 'driver'
link=$(cat "$tc/link")
irq=$(printf '%s\n' "$link" | awk '{print $2}' | cut -d= -f2)
case "$irq" in ''|*[!0-9]*) fail 'IRQ number' ;; esac
[ "$(cat "/sys/kernel/irq/$irq/hwirq")" = 3 ] || fail 'IRQ pin'
[ "$(cat "/sys/kernel/irq/$irq/chip_name")" = gpa8 ] || fail 'IRQ bank'
[ "$(cat "/sys/kernel/irq/$irq/actions")" = shiba-max77759-alert ] || fail 'IRQ owner'
printf '%s\n' "$link"
cat "$tc/status" "$tc/data_path"

case "$1" in
    early|probe|arm)
        case "$link" in
            "new "*" enabled=0 threads=0 cc=0 power=0 errors=0 faulted=0") ;;
            *) fail 'inactive port' ;;
        esac
        [ "$1" != probe ] || exit 0
        case "$(cat "$tc/status")" in
            "cc=0x13 "*" detect=1 present=1"|"cc=0x1c "*" detect=1 present=1") ;;
            *) fail 'inherited sink' ;;
        esac
        [ "$(cat "$tc/data_path")" = 'switch=0x09 role=0x0a bc_ctrl=0x81 bc_status=0x01' ] ||
            fail 'inherited USB data path'
        printf '%s\n' arm >"$tc/arm"
        link=$(cat "$tc/link")
        printf '%s\n' "$link"
        case "$link" in
            "armed "*" enabled=1 "*" errors=0 faulted=0") ;;
            *) fail 'armed port' ;;
        esac
        ;;
    check)
        case "$link" in
            "managing "*" enabled=1 "*" errors=0 faulted=0") ;;
            *) fail 'active port' ;;
        esac
        [ -e /sys/class/typec/port0-partner ] || fail 'USB-C partner'
        [ "$(cat /sys/class/typec/port0/data_role)" = '[device]' ] || fail 'data role'
        [ "$(cat /sys/class/typec/port0/power_role)" = '[sink]' ] || fail 'power role'
        ;;
esac
