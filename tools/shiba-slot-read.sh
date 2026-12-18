#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Run over pinned SSH on the handheld profile. Only emit digests and status.
set -euo pipefail

[[ $(findmnt -n -o SOURCE /) == /dev/mapper/mobile-root ]]
[[ -e /sys/class/block/$(basename "$(readlink -f /dev/mapper/mobile-root)")/slaves/sda35 ]]
grep -Eq '(^| )shiba_trial=(handheld-[12]|slot-maintenance-1|keymint-info-1|keymint-test-1|usb-reconnect-[12])( |$)' /proc/cmdline

check_block() {
    local dev=$1 name=$2 sectors=$3
    [[ -b /dev/$dev && $(readlink -f "/dev/disk/by-partlabel/$name") == "/dev/$dev" ]]
    [[ $(cat "/sys/class/block/$dev/size") == "$sectors" ]]
    [[ $(awk '{print $5}' "/sys/class/block/$dev/stat") == 0 ]]
}

check_update() {
    local command record
    check_block sda3 misc 2048
    # Only inspect the first command byte and the Virtual A/B prefix at 32 KiB.
    command=$(dd if=/dev/sda3 bs=4096 count=1 iflag=direct status=none | od -An -tx1 -N1)
    record=$(dd if=/dev/sda3 bs=4096 skip=8 count=1 iflag=direct status=none | od -An -tx1 -N7)
    [[ $command == ' 00' && $record =~ ^[[:space:]]*02\ b0\ 0a\ 74\ 56\ 00\ 0[01]$ ]] ||
        { echo 'Pending boot command or unexpected Virtual A/B record' >&2; exit 1; }
    check_block sda3 misc 2048
    echo 'misc command-empty merge-none'
}

measure() {
    local name=$1 dev=$2 sectors=$3 pages=$4 result
    check_block "$dev" "$name" "$sectors"
    result=$(timeout 12 dd "if=/dev/$dev" bs=4096 "count=$pages" iflag=direct status=none | sha256sum)
    check_block "$dev" "$name" "$sectors"
    printf '%s %s %s\n' "$name" "$((pages * 4096))" "${result%% *}"
}

check_update
for slot in a b; do
    if [[ $slot == a ]]; then
        offset=0 lun=sdb
    else
        offset=10 lun=sdc
    fi
    while read -r name part sectors pages; do
        measure "${name}_$slot" "sda$((offset + part))" "$sectors" "$pages"
    done <<'END'
boot 13 131072 16384
init_boot 14 16384 2048
vendor_boot 15 131072 16384
vendor_kernel_boot 16 131072 16384
dtbo 17 32768 4096
vbmeta 18 128 2
pvmfw 21 2048 256
modem 22 409600 27623
END
    # Only the signed FBPK payload ranges. Skip calibration and DPM.
    while read -r name part sectors pages; do
        measure "${name}_$slot" "$lun$part" "$sectors" "$pages"
    done <<'END'
bl1 1 32 4
pbl 2 160 12
bl2 3 1080 131
abl 5 8192 463
bl31 6 512 28
tzsw 7 40960 2031
gsa 8 2048 101
gsa_bl1 9 192 8
ldfw 10 8192 584
gcf 12 704 2
END
done
check_update
