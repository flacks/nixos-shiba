#!/bin/busybox sh
# Read-only UFS -> RAM. No block output, mount, ioctl or persistent mutation.
set -eu
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }

check_identity() {
    test "$(bb uname -r)" = 7.3.0-rc7-shiba-ufsro3
    disks=0
    partitions=0
    matches=0
    boot=
    for path in /sys/class/block/sd*; do
        test -e "$path" || continue
        read -r ro <"$path/ro"
        test "$ro" = 1
        if test ! -e "$path/partition"; then
            disks=$((disks + 1))
            continue
        fi
        partitions=$((partitions + 1))
        labels=0
        while IFS='=' read -r key value; do
            if test "$key" = PARTNAME; then
                labels=$((labels + 1))
                if test "$value" = boot_a; then
                    matches=$((matches + 1))
                    boot=${path##*/}
                fi
            fi
        done <"$path/uevent"
        test "$labels" = 1
    done
    test "$disks" = 4
    test "$partitions" = 62
    test "$matches" = 1
    case "$boot" in sd[a-d][0-9]*) ;; *) return 1 ;; esac
    part=$(bb readlink -f "/sys/class/block/$boot")
    read -r start <"$part/start"
    read -r size <"$part/size"
    test "$start" = 1227824
    test "$size" = 131072
    disk=${part%/*}
    read -r lbs <"$disk/queue/logical_block_size"
    read -r pbs <"$disk/queue/physical_block_size"
    test "$lbs" = 4096
    test "$pbs" = 4096
    hctl=$(bb readlink -f "$disk/device")
    case "${hctl##*/}" in *:0:0:0) ;; *) return 1 ;; esac
    cursor=$disk
    while test ! -e "$cursor/of_node"; do
        test "$cursor" != / && test -n "$cursor"
        cursor=${cursor%/*}
    done
    test "$(bb readlink -f "$cursor/of_node")" = /sys/firmware/devicetree/base/shiba-ufs-handoff/ufs@13200000
    test "$(bb readlink -f "$cursor/driver")" = /sys/bus/platform/drivers/exynos-ufshc
    test -b "/dev/$boot"
    IFS=: read -r major minor <"$part/dev"
    devt=$(bb printf '%x:%x' "$major" "$minor")
    test "$(bb stat -c %t:%T "/dev/$boot")" = "$devt"
}

check_identity
# Atomic mkdir also prevents a second preparation in the same RAM boot.
bb mkdir /run/ufs-boot-a-backup-72
check_identity
bb dd if="/dev/$boot" of=/run/ufs-boot-a-backup-72/boot-a.bin bs=4096 count=16384 iflag=direct
test "$(bb stat -c %s /run/ufs-boot-a-backup-72/boot-a.bin)" = 67108864
check_identity
bb dd if="/dev/$boot" of=/run/ufs-boot-a-backup-72/boot-a-second.bin bs=4096 count=16384 iflag=direct
test "$(bb stat -c %s /run/ufs-boot-a-backup-72/boot-a-second.bin)" = 67108864
bb cmp /run/ufs-boot-a-backup-72/boot-a.bin /run/ufs-boot-a-backup-72/boot-a-second.bin
check_identity
bb rm /run/ufs-boot-a-backup-72/boot-a-second.bin
bb chmod 400 /run/ufs-boot-a-backup-72/boot-a.bin
digest=$(bb sha256sum /run/ufs-boot-a-backup-72/boot-a.bin)
digest=${digest%% *}
printf 'SHIBA_UFS_BACKUP_READY partition=boot_a lun=0 start512=1227824 size512=131072 lbs=4096 bytes=67108864 sha256=%s\n' "$digest"
