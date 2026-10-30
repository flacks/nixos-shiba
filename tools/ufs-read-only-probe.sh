#!/bin/busybox sh
# No mount, persistent output or policy operation. Block data are only read.
set -eu
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }
emit() { echo "<6>$*" >/dev/kmsg; }
trial=${SHIBA_DEBUG_TRIAL:-mainline-ufs-read-only-71}
case "$trial" in mainline-ufs-read-only-71|mainline-ufs-bounded-write-73|mainline-ufs-block-write-75|mainline-ram-crypto-80) ;; *) exit 1 ;; esac
attempt=0
while [ "$attempt" -lt 30 ]; do
    disks=0
    boot=
    boot_count=0
    for path in /sys/class/block/sd*; do
        [ -e "$path" ] || continue
        if [ ! -e "$path/partition" ]; then
            disks=$((disks + 1))
        else
            while IFS='=' read -r key value; do
                if [ "$key" = PARTNAME ] && [ "$value" = boot_b ]; then
                    boot=${path##*/}
                    boot_count=$((boot_count + 1))
                fi
            done <"$path/uevent"
        fi
    done
    [ "$disks" -eq 4 ] && [ "$boot_count" -eq 1 ] && break
    bb sleep 1
    attempt=$((attempt + 1))
done
emit "SHIBA_UFS_INVENTORY_BEGIN trial=$trial disks=$disks"
bad=0
for path in /sys/class/block/sd*; do
    [ -e "$path" ] || continue
    read -r ro <"$path/ro"
    read -r size <"$path/size"
    start=0
    partname=-
    if [ -e "$path/partition" ]; then
        read -r start <"$path/start"
        while IFS='=' read -r key value; do
            [ "$key" != PARTNAME ] || partname=$value
        done <"$path/uevent"
    fi
    # Labels are untrusted GPT bytes; never place arbitrary bytes in the log.
    case "$partname" in *[!a-zA-Z0-9_.-]*|'') partname=invalid; bad=1 ;; esac
    emit "SHIBA_UFS_BLOCK trial=$trial name=${path##*/} ro=$ro start512=$start size512=$size partname=$partname"
    expected_ro=1
    if [ "$trial" = mainline-ufs-block-write-75 ]; then
        case "${path##*/}" in sda|sda[0-9]*) expected_ro=0 ;; esac
    fi
    [ "$ro" = "$expected_ro" ] || bad=1
done
emit "SHIBA_UFS_INVENTORY_END trial=$trial bad=$bad"
if [ "$bad" -ne 0 ] || [ "$disks" -ne 4 ] || [ "$boot_count" -ne 1 ]; then
    emit "SHIBA_UFS_ERROR trial=$trial phase=inventory"
    exit 1
fi
case "$boot" in sda[0-9]*|sdb[0-9]*|sdc[0-9]*|sdd[0-9]*) ;; *) exit 1 ;; esac
test -b "/dev/$boot"
read -r size <"/sys/class/block/$boot/size"
test "$size" = 131072
bb mkdir -p /run/ufs
# Two direct reads of 64 KiB from the Android boot image, compared only in RAM.
bb dd if="/dev/$boot" of=/run/ufs/boot-b-first bs=4096 count=16 iflag=direct
bb dd if="/dev/$boot" of=/run/ufs/boot-b-second bs=4096 count=16 iflag=direct
test "$(bb stat -c %s /run/ufs/boot-b-first)" = 65536
test "$(bb stat -c %s /run/ufs/boot-b-second)" = 65536
bb cmp /run/ufs/boot-b-first /run/ufs/boot-b-second
digest=$(bb sha256sum /run/ufs/boot-b-first)
digest=${digest%% *}
emit "SHIBA_UFS_READ_PROOF trial=$trial partition=boot_b bytes=65536 reads=2 direct=1 sha256=$digest"
