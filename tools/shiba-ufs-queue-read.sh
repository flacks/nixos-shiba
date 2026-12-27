#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Via pinned SSH on the installed Shiba root, before and after freezer-cycle.
# Keep even the aggregate digest private. No output until all four disks pass.
set -euo pipefail

host=/sys/devices/platform/shiba-ufs-handoff/13200000.ufs
[[ $(findmnt -rn -o SOURCE,FSTYPE /) == "/dev/mapper/mobile-root ext4" ]]
[[ -e /sys/class/block/$(basename "$(readlink -f /dev/mapper/mobile-root)")/slaves/sda35 ]]
[[ $(readlink -f "$host/driver") == /sys/bus/platform/drivers/exynos-ufshc ]]

check_disk() {
    local lun=$1 disk=$2 size=$3 ro=$4 major minor before sectors after blocks digest
    local device="/dev/$disk"

    cd "/sys/class/block/$disk"
    [[ $(readlink -f device) == "$host/host0/target0:0:0/0:0:0:$lun" ]]
    [[ $(readlink -f device/driver) == /sys/bus/scsi/drivers/sd ]]
    [[ $(cat device/state) == running && $(cat device/power/runtime_status) == active ]]
    [[ $(cat size) == "$size" && $(cat ro) == "$ro" ]]
    [[ $(cat queue/logical_block_size) == 4096 && $(cat queue/physical_block_size) == 4096 ]]
    [[ -b $device && ! -L $device ]]
    read -r major minor < <(stat -Lc '%t %T' "$device")
    [[ $(cat dev) == "$((16#$major)):$((16#$minor))" ]]

    read -r before _ sectors _ <stat
    # Disk-wide counters cannot prove the length of our own read. The
    # two pipe consumers can finish in either order.
    digest=$(
        { dd if="$device" bs=4096 skip=1 count=1 iflag=direct status=none |
            tee >(wc -c >&3) | sha256sum; } 3>&1
    )
    case $digest in
        4096$'\n'*) digest=${digest#*$'\n'} ;;
        *$'\n'4096) digest=${digest%$'\n'*} ;;
        *) return 1 ;;
    esac
    read -r after _ blocks _ <stat
    # Other I/O may complete concurrently, particularly on the root LUN.
    (( after > before && blocks >= sectors + 8 ))
    [[ $digest =~ ^[0-9a-f]{64}'  -'$ ]]
    printf '%s\n' "${digest%% *}"
}

# Do not stream partial results on failure.
digests=$(
    set -e
    check_disk 0 sda 499490816 0
    check_disk 1 sdb 65536 1
    check_disk 2 sdc 65536 1
    check_disk 3 sdd 8192 1
)
printf '%s\n' "$digests" | sha256sum | cut -d' ' -f1
