#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Read the two Pixel slot records. Never emit reserved bytes.
set -euo pipefail
export LC_ALL=C

decode_slots() {
    # See device/google/gs-common/bootctrl/aidl/DevInfo.h.
    od -An -v -tu1 -w8 -N128 | awk '
        function report(slot, retries, flags) {
            printf "slot=%s active=%d successful=%d unbootable=%d retries=%d fastboot_ok=%d\n",
                slot, int(flags/4)%2, int(flags/2)%2, flags%2, retries, int(flags/8)%2
        }
        NR == 1 {
            magic = ($1 == 68 && $2 == 69 && $3 == 86 && $4 == 73)
            major = $5 + 256*$6
            minor = $7 + 256*$8
        }
        NR == 7 { ar = $1; af = $2; br = $5; bf = $6 }
        END {
            if (NR != 16 || NF != 8 || !magic || major != 3 || minor < 3 ||
                ar > 3 || br > 3 || af > 15 || bf > 15) {
                print "Unsupported or incomplete Pixel slot record" > "/dev/stderr"
                exit 1
            }
            printf "devinfo=%d.%d\n", major, minor
            report("a", ar, af)
            report("b", br, bf)
        }'
}

if [[ $# == 1 && $1 == --decode ]]; then
    decode_slots
    exit
fi
[[ $# == 0 ]]
check_devinfo() {
    [[ -b /dev/sdd1 && $(readlink -f /dev/disk/by-partlabel/devinfo) == /dev/sdd1 ]]
    [[ $(cat /sys/class/block/sdd1/size) == 16 ]]
    [[ $(awk '{print $5}' /sys/class/block/sdd1/stat) == 0 ]]
}

grep -Eq '(^| )shiba_trial=(handheld-[12]|slot-maintenance-1|keymint-info-1|keymint-test-1|usb-reconnect-[12])( |$)' /proc/cmdline
[[ $(findmnt -n -o SOURCE /) == /dev/mapper/mobile-root ]]
check_devinfo
result=$(dd if=/dev/sdd1 bs=4096 count=1 iflag=direct status=none | decode_slots)
check_devinfo
printf '%s\n' "$result"
