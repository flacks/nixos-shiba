#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Optional physical check after a successful Phosh device PM trial.
# Read at most one tap. Never grab the device or emit input data.
set -euo pipefail

tap() {
    # ARM64 input_event, split into twelve unsigned 16-bit words.
    # Ignore timestamps and positions. Require both the MT tracking
    # transition and BTN_TOUCH in each of the two boundary frames.
    local -a words
    local i value end=$((SECONDS + 420)) frames=0 slot=0 pending=0 contact=0 pressed=0
    for ((i=0; i<1024 && SECONDS<end; i++)); do
        read -r -t "$((end - SECONDS))" -a words <&8
        (( ${#words[@]} == 12 ))
        value=$((words[10] + (words[11] << 16)))
        case ${words[8]}/${words[9]} in
            0/0) # SYN_REPORT
                (( pending && contact == pressed && (frames || contact) ))
                (( contact )) || return 0
                ((++frames))
                pending=0
                continue ;;
            3/47) # ABS_MT_SLOT
                (( !frames && !pending && !slot && value < 10 ))
                slot=1
                continue ;;
            3/57) # ABS_MT_TRACKING_ID
                if ((value == 4294967295)); then
                    (( frames && contact ))
                    contact=0
                else
                    (( !frames && !contact && value < 65536 ))
                    contact=1
                fi ;;
            1/330) # BTN_TOUCH
                (( value == contact && pressed != contact ))
                pressed=$contact ;;
            3/0|3/1|3/48|3/53|3/54) (( contact )) ;;
            *) return 1 ;;
        esac
        pending=1
    done
    return 1
}

lock_time() {
    local result
    result=$(runuser -u "$user" -- env XDG_RUNTIME_DIR="/run/user/$uid" \
        busctl --address="unix:path=/run/user/$uid/bus" call \
        org.gnome.ScreenSaver /org/gnome/ScreenSaver org.gnome.ScreenSaver GetActiveTime)
    [[ $result =~ ^u\ ([1-9][0-9]*)$ ]] || return 1
    echo "${BASH_REMATCH[1]}"
}
interrupts() {
    awk '/goodix-berlin$/ {n++; for (i=2;i<=10;i++) s+=$i}
         END {if (n!=1) exit 1; print s+0}' /proc/interrupts
}
close_reader() {
    exec 8<&-
    kill "$reader" 2>/dev/null || :
    wait "$reader" || :
    exec 7<&-
}

[[ $EUID == 0 && $# == 0 && $(uname -m) == aarch64 ]]
[[ $(tr ' ' '\n' </proc/cmdline | grep '^shiba\.phosh_devpm=') == shiba.phosh_devpm=1 ]]
[[ $(dmesg | grep -Fc 'phosh freezer thawed host idle') == 1 ]]
user=$(systemctl show phosh.service -p User --value)
uid=$(id -u -- "$user")
(( uid > 0 ))
nodes=()
for n in /sys/class/input/event*; do
    if [[ "$n/device/device" -ef /sys/bus/spi/devices/spi23.0 &&
          $(<"$n/device/name") == 'Goodix Berlin Capacitive TouchScreen' ]]; then
        nodes+=("/dev/input/${n##*/}")
    fi
done
[[ ${#nodes[@]} == 1 && -c ${nodes[0]} && ! -L ${nodes[0]} ]]
before=$(lock_time)
start=$SECONDS
irq=$(interrupts)
exec 7<"${nodes[0]}"
exec 8< <(exec stdbuf -oL od -An -v -tu2 -w24 <&7)
reader=$!
trap close_reader EXIT
echo "Ready for one tap"
tap
close_reader
trap - EXIT
after=$(lock_time)
end_irq=$(interrupts)
# GetActive can change on screen wake. The lock timer must continue.
(( end_irq > irq && after >= before && after - before + 2 >= SECONDS - start ))
echo "Goodix interrupt, press, release and Phosh lock time verified"
