#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Run over installed SSH on the USB-only fixed-sink image.
set -eu

fail() {
    printf 'Shiba USB check failed at %s\n' "$1" >&2
    exit 1
}

[ "$#" = 1 ] || fail 'usage: probe | arm | check'
case "$1" in probe|arm|check) ;; *) fail 'mode' ;; esac
trial=$(tr ' ' '\n' </proc/cmdline | grep '^shiba_trial=') || fail 'trial'
[ "$trial" = shiba_trial=usb-reconnect-1 ] || fail 'trial'
[ "$(uname -r)" = 7.3.0-rc7-shiba-mobile-root1 ] || fail 'kernel release'
[ "$(findmnt -rn -o SOURCE,FSTYPE /)" = '/dev/mapper/mobile-root ext4' ] || fail 'root'
[ "$(cat /sys/class/watchdog/watchdog0/state)" = active ] || fail 'watchdog'
[ "$(cat /sys/class/net/usb0/carrier)" = 1 ] || fail 'carrier'
udc=/sys/class/udc/11210000.usb
[ "$(cat "$udc/state")" = configured ] || fail 'USB gadget'
[ "$(cat "$udc/current_speed")" = high-speed ] || fail 'USB speed'
bus=/sys/bus/i2c/devices/i2c-20
tc=/sys/bus/i2c/devices/20-0025
[ "$(cat "$bus/name")" = zuma-hsi2c-adapter-only ] || fail 'HSI2C11'
if [ "$1" = probe ] && [ ! -e "$tc" ]; then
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
    probe|arm)
        case "$link" in
            "new "*" enabled=0 threads=0 cc=0 power=0 errors=0 faulted=0") ;;
            *) fail 'inactive port' ;;
        esac
        [ "$1" = arm ] || exit 0
        case "$(cat "$tc/status")" in
            "cc=0x13 "*" detect=1 present=1") ;;
            *) fail 'inherited sink' ;;
        esac
        [ "$(cat "$tc/data_path")" = 'switch=0x09 role=0x0a bc_ctrl=0x81 bc_status=0x01' ] ||
            fail 'inherited USB-Cereal data path'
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
