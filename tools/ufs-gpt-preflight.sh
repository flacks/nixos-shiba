#!/bin/busybox sh
# No data reads or writes: prove the original diagnostic cohort is idle.
set -eu
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }
test "$#" -eq 0
test "${SHIBA_DEBUG_TRIAL:-}" = mainline-gpt-original-v1
release=$(bb uname -r)
test "$release" = 7.3.0-rc7-shiba-gpt-original1
read -r uptime rest </proc/uptime
test "${uptime%%.*}" -lt 300
test ! -e /sys/class/block/sda35
disks=0
partitions=0
matches=0
for path in /sys/class/block/sd*; do
    test -e "$path" || continue
    read -r ro <"$path/ro"
    test "$ro" = 1
    test -d "$path/holders"
    for holder in "$path"/holders/*; do test ! -e "$holder"; done
    if test ! -e "$path/partition"; then
        disks=$((disks + 1))
        read -r logical <"$path/queue/logical_block_size"
        read -r physical <"$path/queue/physical_block_size"
        test "$logical" = 4096
        test "$physical" = 4096
        continue
    fi
    partitions=$((partitions + 1))
    labels=0
    while IFS='=' read -r key value; do
        if test "$key" = PARTNAME; then
            labels=$((labels + 1))
            if test "$value" = userdata; then
                matches=$((matches + 1))
                test "${path##*/}" = sda34
                read -r number <"$path/partition"
                read -r start <"$path/start"
                read -r size <"$path/size"
                test "$number" = 34
                test "$start" = 19599152
                test "$size" = 479891624
            fi
        fi
    done <"$path/uevent"
    test "$labels" = 1
done
test "$disks" = 4
test "$partitions" = 62
test "$matches" = 1
disk=$(bb readlink -f /sys/class/block/sda)
read -r size <"$disk/size"
read -r devt <"$disk/dev"
test "$size" = 499490816
test "$devt" = 8:0
test -b /dev/sda
node_devt=$(bb stat -c %t:%T /dev/sda)
test "$node_devt" = 8:0
hctl=$(bb readlink -f "$disk/device")
test "${hctl##*/}" = 0:0:0:0
cursor=$disk
while test ! -e "$cursor/of_node"; do
    test "$cursor" != /
    test -n "$cursor"
    cursor=${cursor%/*}
done
node=$(bb readlink -f "$cursor/of_node")
driver=$(bb readlink -f "$cursor/driver")
test "$node" = /sys/firmware/devicetree/base/shiba-ufs-handoff/ufs@13200000
test "$driver" = /sys/bus/platform/drivers/exynos-ufshc
bb zcat /proc/config.gz >/run/shiba-gpt-original/kernel.config
gpt=0
readonly=0
handoff=0
swap=0
swap_enabled=invalid
while IFS= read -r setting; do
    case "$setting" in
        CONFIG_SHIBA_UFS_GPT_TEST=y) gpt=$((gpt + 1)) ;;
        CONFIG_SHIBA_UFS_READ_ONLY=y) readonly=$((readonly + 1)) ;;
        CONFIG_SHIBA_UFS_HANDOFF=y) handoff=$((handoff + 1)) ;;
        CONFIG_SHIBA_UFS_GPT_TEST=*|CONFIG_SHIBA_UFS_READ_ONLY=*|CONFIG_SHIBA_UFS_HANDOFF=*) exit 1 ;;
        CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST=y|CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST=m|\
        CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=y|CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=m|\
        CONFIG_SHIBA_UFS_FILESYSTEM_TEST=y|CONFIG_SHIBA_UFS_FILESYSTEM_TEST=m|\
        CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST=y|CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST=m|\
        CONFIG_SHIBA_UFS_ROOT_WRITE=y|CONFIG_SHIBA_UFS_ROOT_WRITE=m) exit 1 ;;
        CONFIG_SWAP=y) swap=$((swap + 1)); swap_enabled=yes ;;
        '# CONFIG_SWAP is not set') swap=$((swap + 1)); swap_enabled=no ;;
        CONFIG_SWAP=*) exit 1 ;;
    esac
done </run/shiba-gpt-original/kernel.config
test "$gpt" = 1
test "$readonly" = 1
test "$handoff" = 1
test "$swap" = 1
if test "$swap_enabled" = no; then
    test ! -e /proc/swaps
else
    rows=0
    while read -r filename type size used priority extra; do
        rows=$((rows + 1))
        test "$rows" = 1
        test "$filename" = Filename
        test "$type" = Type
        test "$size" = Size
        test "$used" = Used
        test "$priority" = Priority
        test -z "$extra"
    done </proc/swaps
    test "$rows" = 1
fi
rows=0
while read -r source mountpoint type rest; do
    rows=$((rows + 1))
    test -n "$source"
    test -n "$mountpoint"
    case "$type" in rootfs|tmpfs|devtmpfs|proc|sysfs|devpts|configfs) ;; *) exit 1 ;; esac
done </proc/mounts
test "$rows" -gt 0
