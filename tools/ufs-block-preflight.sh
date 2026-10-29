#!/bin/busybox sh
# Direct full-partition hash and fixed identity gate. No target-data output.
set -eu
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }
phase=${1:-invalid}
case "$phase" in before|after) ;; *) exit 1 ;; esac
test "${SHIBA_DEBUG_TRIAL:-}" = mainline-ufs-block-write-75
test "$(bb uname -r)" = 7.3.0-rc7-shiba-ufs-block1
if [ "$phase" = before ]; then
    # Wait only for scan discovery; validation and the transaction get no retry.
    attempt=0
    while [ "$attempt" -lt 20 ]; do
        ready_disks=0
        ready_parts=0
        for path in /sys/class/block/sd*; do
            test -e "$path" || continue
            if test -e "$path/partition"; then ready_parts=$((ready_parts + 1));
            else ready_disks=$((ready_disks + 1)); fi
        done
        [ "$ready_disks" -eq 4 ] && [ "$ready_parts" -eq 62 ] && break
        bb sleep 1
        attempt=$((attempt + 1))
    done
    read -r uptime rest </proc/uptime
    test "${uptime%%.*}" -lt 60
fi
disks=0
partitions=0
matches=0
boot=
for path in /sys/class/block/sd*; do
    test -e "$path" || continue
    read -r ro <"$path/ro"
    actual=$(bb readlink -f "$path")
    case "$actual/" in
        */block/sda/*|*/block/sda/) test "$ro" = 0 ;;
        *) test "$ro" = 1 ;;
    esac
    test -d "$path/holders"
    for holder in "$path"/holders/*; do test ! -e "$holder"; done
    if test ! -e "$path/partition"; then
        disks=$((disks + 1))
        read -r lbs <"$path/queue/logical_block_size"
        read -r pbs <"$path/queue/physical_block_size"
        test "$lbs" = 4096
        test "$pbs" = 4096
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
test "$boot" = sda13
part=$(bb readlink -f "/sys/class/block/$boot")
disk=${part%/*}
test "${disk##*/}" = sda
read -r start <"$part/start"
read -r size <"$part/size"
test "$start" = 1227824
test "$size" = 131072
read -r size <"$disk/size"
test "$size" = 499490816
hctl=$(bb readlink -f "$disk/device")
case "${hctl##*/}" in *:0:0:0) ;; *) exit 1 ;; esac
cursor=$disk
while test ! -e "$cursor/of_node"; do
    test "$cursor" != / && test -n "$cursor"
    cursor=${cursor%/*}
done
test "$(bb readlink -f "$cursor/of_node")" = /sys/firmware/devicetree/base/shiba-ufs-handoff/ufs@13200000
test "$(bb readlink -f "$cursor/driver")" = /sys/bus/platform/drivers/exynos-ufshc
test "$(bb tr '\000' '\n' </sys/firmware/devicetree/base/compatible)" = 'google,ZUMA SHIBA'
test "$(bb tr '\000' '\n' <"$cursor/of_node/compatible")" = google,zumapro-ufs
test -b "/dev/$boot"
test -b /dev/sda
read -r devt <"$disk/dev"
test "$devt" = 8:0
test "$(bb stat -c %t:%T /dev/sda)" = 8:0
IFS=: read -r major minor <"$part/dev"
devt=$(bb printf '%x:%x' "$major" "$minor")
test "$devt" = 8:d
test "$(bb stat -c %t:%T "/dev/$boot")" = "$devt"
# CONFIG_SWAP=n omits /proc/swaps entirely. Prove the running kernel's
# configuration instead of interpreting an unavailable table as empty.
bb zcat /proc/config.gz >/run/ufs-block/kernel.config
swap_symbols=0
swap_enabled=invalid
block_symbols=0
ro_symbols=0
raw_symbols=0
handoff_symbols=0
while IFS= read -r setting; do
    case "$setting" in
        'CONFIG_SWAP=y') swap_symbols=$((swap_symbols + 1)); swap_enabled=yes ;;
        '# CONFIG_SWAP is not set') swap_symbols=$((swap_symbols + 1)); swap_enabled=no ;;
        CONFIG_SWAP=*) exit 1 ;;
        'CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=y') block_symbols=$((block_symbols + 1)) ;;
        '# CONFIG_SHIBA_UFS_READ_ONLY is not set') ro_symbols=$((ro_symbols + 1)) ;;
        '# CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST is not set') raw_symbols=$((raw_symbols + 1)) ;;
        'CONFIG_SHIBA_UFS_HANDOFF=y') handoff_symbols=$((handoff_symbols + 1)) ;;
        CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=*|CONFIG_SHIBA_UFS_READ_ONLY=*|CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST=*|CONFIG_SHIBA_UFS_HANDOFF=*|'# CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST is not set'|'# CONFIG_SHIBA_UFS_HANDOFF is not set') exit 1 ;;
    esac
done </run/ufs-block/kernel.config
test "$swap_symbols" = 1
test "$block_symbols" = 1
test "$ro_symbols" = 1
# Kconfig can omit this option when its READ_ONLY prerequisite is disabled.
# An active assignment was rejected above; tolerate at most one unset line.
test "$raw_symbols" -le 1
test "$handoff_symbols" = 1
if [ "$swap_enabled" = no ]; then
    test ! -e /proc/swaps
else
    swap_rows=0
    while read -r filename type size used priority extra; do
        swap_rows=$((swap_rows + 1))
        test "$swap_rows" = 1
        test "$filename" = Filename
        test "$type" = Type
        test "$size" = Size
        test "$used" = Used
        test "$priority" = Priority
        test -z "$extra"
    done </proc/swaps
    test "$swap_rows" = 1
fi
while read -r source mountpoint type rest; do
    case "$type" in rootfs|tmpfs|devtmpfs|proc|sysfs|devpts|configfs) ;; *) exit 1 ;; esac
done </proc/mounts
test "$(bb stat -c %s /etc/shiba/boot-a.prefix)" = 65536
digest=$(bb sha256sum /etc/shiba/boot-a.prefix)
test "${digest%% *}" = a88740793ccebd73dff50242a40a190302a5089c382dc5cac2108139b45acc55
bb dd if="/dev/$boot" of="/run/ufs-block/$phase.full" bs=4096 count=16384 iflag=direct
test "$(bb stat -c %s "/run/ufs-block/$phase.full")" = 67108864
digest=$(bb sha256sum "/run/ufs-block/$phase.full")
digest=${digest%% *}
test "$digest" = 1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478
printf 'SHIBA_UFS_BLOCK_HASH phase=%s partition=boot_a bytes=67108864 direct=1 ro=0 sha256=%s\n' "$phase" "$digest"
