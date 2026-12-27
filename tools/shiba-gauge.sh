#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Read an existing gauge with --registered. Otherwise use a temporary client.
set -eu

case "$#:${1-}" in
    0:) mode=temporary ;;
    1:--registered) mode=registered ;;
    *) echo 'usage: shiba-gauge.sh [--registered]' >&2; exit 2 ;;
esac
bus=/sys/bus/i2c/devices/i2c-20
stock=/sys/firmware/devicetree/base/hsi2c@10CB0000/max77759fg@36
tcpc=/sys/bus/i2c/devices/20-0025
client=/sys/bus/i2c/devices/20-0036
supply=/sys/class/power_supply/shiba-battery
regs=/sys/kernel/debug/regmap/20-0036/registers

# Link counters are cached. Status and data_path use the shared I2C adapter.
check_port() {
    grep -q '^armed .*enabled=1 .*errors=0 faulted=0$' "$tcpc/link"
    grep -q 'detect=1 present=1$' "$tcpc/status"
    grep -q '^switch=0x09 ' "$tcpc/data_path"
    [ "$(cat /sys/class/net/usb0/carrier)" = 1 ]
}

remove_gauge() {
    [ "$(cat "$client/name")" = shiba-max77759-ro ]
    printf '0x36\n' > "$bus/delete_device"
    [ ! -e "$client" ]
    [ ! -e "$supply" ]
    [ ! -e "$regs" ]
}

[ "$(cat "$bus/name")" = zuma-hsi2c-adapter-only ]
[ "$(readlink -f "$bus/of_node")" = /sys/firmware/devicetree/base/usi@10cb00c0/i2c@10cb0000 ]
[ "$(tr -d '\0' < "$stock/status")" = disabled ]
[ "$(tr -d '\0' < "$stock/compatible")" = maxim,max77759 ]
[ -d /sys/bus/i2c/drivers/max17042 ]
if [ "$mode" = temporary ]; then
    [ ! -e "$client" ] && [ ! -e "$supply" ] && [ ! -e "$regs" ] || exit 1
    check_port
    # Only the Shiba-specific ID selects the restricted regmap.
    trap '' HUP INT TERM
    printf 'shiba-max77759-ro 0x36\n' > "$bus/new_device"
    trap 'remove_gauge' EXIT
    trap 'exit 1' HUP INT TERM
fi
[ "$(cat "$client/name")" = shiba-max77759-ro ]
[ "$(basename "$(readlink "$client/driver")")" = max17042 ]
[ "$(readlink -f "$supply/device")" = "$(readlink -f "$client")" ]
for prop in present capacity temp voltage_now current_now current_avg charge_counter; do
    [ "$(stat -c %a "$supply/$prop")" = 444 ]
done
check_port
for i in 1 2 3 4; do
    echo "sample $i"
    cat "$regs"
    cat "$supply/uevent"
    cat "$regs"
    sleep 0.2
done
check_port
if [ "$mode" = temporary ]; then
    trap '' HUP INT TERM
    trap - EXIT
    remove_gauge
    check_port
    echo 'client removed, USB controller responsive'
else
    [ -r "$supply/uevent" ] && [ -r "$regs" ] || exit 1
    echo 'client retained, USB controller responsive'
fi
