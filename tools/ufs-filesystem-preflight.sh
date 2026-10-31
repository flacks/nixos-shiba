#!/bin/busybox sh
# Fixed identity/configuration gate for the physical filesystem kernel.
set -eu
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }
gate=arguments
report_failure() {
    rc=$?
    trap - EXIT
    if [ "$rc" -ne 0 ]; then
        printf '{"kind":"preflight","accepted":false,"gate":"%s","exit":%d}\n' "$gate" "$rc" || :
    fi
    exit "$rc"
}
trap report_failure EXIT
test "$#" = 0
gate=trial
test "${SHIBA_DEBUG_TRIAL:-}" = mainline-ufs-filesystem-v1
gate=release
test "$(bb uname -r)" = 7.3.0-rc7-shiba-ufs-fs1
gate=discovery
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
disks=0
partitions=0
matches=0
boot=
for path in /sys/class/block/sd*; do
    test -e "$path" || continue
    gate=ro-${path##*/}
    read -r ro <"$path/ro"
    actual=$(bb readlink -f "$path")
    case "$actual/" in
        */block/sda/*|*/block/sda/) test "$ro" = 0 ;;
        *) test "$ro" = 1 ;;
    esac
    gate=holders-${path##*/}
    test -d "$path/holders"
    for holder in "$path"/holders/*; do test ! -e "$holder"; done
    if test ! -e "$path/partition"; then
        disks=$((disks + 1))
        gate=block-size-${path##*/}
        read -r lbs <"$path/queue/logical_block_size"
        read -r pbs <"$path/queue/physical_block_size"
        test "$lbs" = 4096
        test "$pbs" = 4096
        continue
    fi
    partitions=$((partitions + 1))
    gate=labels-${path##*/}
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
gate=inventory
test "$disks" = 4
test "$partitions" = 62
test "$matches" = 1
test "$boot" = sda13
gate=boot-geometry
part=$(bb readlink -f "/sys/class/block/$boot")
disk=${part%/*}
test "${disk##*/}" = sda
read -r start <"$part/start"
read -r size <"$part/size"
test "$start" = 1227824
test "$size" = 131072
read -r size <"$disk/size"
test "$size" = 499490816
gate=lun-identity
hctl=$(bb readlink -f "$disk/device")
case "${hctl##*/}" in *:0:0:0) ;; *) exit 1 ;; esac
gate=controller-node
cursor=$disk
while test ! -e "$cursor/of_node"; do
    test "$cursor" != / && test -n "$cursor"
    cursor=${cursor%/*}
done
test "$(bb readlink -f "$cursor/of_node")" = /sys/firmware/devicetree/base/shiba-ufs-handoff/ufs@13200000
gate=controller-driver
test "$(bb readlink -f "$cursor/driver")" = /sys/bus/platform/drivers/exynos-ufshc
gate=root-compatible
# OF matches complete NUL-delimited compatible strings without case sensitivity.
# BusyBox ash read -d preserves embedded newlines and ignores unterminated tails.
root_matches=0
while IFS= read -r -d '' compatible; do
    case "$compatible" in
        [gG][oO][oO][gG][lL][eE],[zZ][uU][mM][aA]\ [sS][hH][iI][bB][aA])
            root_matches=1
            break
            ;;
    esac
done </sys/firmware/devicetree/base/compatible
test "$root_matches" = 1
gate=controller-compatible
test "$(bb tr '\000' '\n' <"$cursor/of_node/compatible")" = google,zumapro-ufs
gate=block-device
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
gate=kernel-config
bb zcat /proc/config.gz >/run/shiba-ufs-filesystem/kernel.config
swap_symbols=0
swap_enabled=invalid
fs_symbols=0
ro_symbols=0
handoff_symbols=0
raw_unset=0
block_unset=0
restore_unset=0
while IFS= read -r setting; do
    case "$setting" in
        'CONFIG_SWAP=y') swap_symbols=$((swap_symbols + 1)); swap_enabled=yes ;;
        '# CONFIG_SWAP is not set') swap_symbols=$((swap_symbols + 1)); swap_enabled=no ;;
        'CONFIG_SHIBA_UFS_FILESYSTEM_TEST=y') fs_symbols=$((fs_symbols + 1)) ;;
        '# CONFIG_SHIBA_UFS_READ_ONLY is not set') ro_symbols=$((ro_symbols + 1)) ;;
        'CONFIG_SHIBA_UFS_HANDOFF=y') handoff_symbols=$((handoff_symbols + 1)) ;;
        '# CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST is not set') raw_unset=$((raw_unset + 1)) ;;
        '# CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST is not set') block_unset=$((block_unset + 1)) ;;
        '# CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST is not set') restore_unset=$((restore_unset + 1)) ;;
        CONFIG_SWAP=*|CONFIG_SHIBA_UFS_IMAGE_RESTORE_TEST=*|CONFIG_SHIBA_UFS_READ_ONLY=*|CONFIG_SHIBA_UFS_HANDOFF=*|CONFIG_SHIBA_UFS_PREFIX_WRITE_TEST=*|CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST=*|CONFIG_SHIBA_UFS_FILESYSTEM_TEST=*|'# CONFIG_SHIBA_UFS_FILESYSTEM_TEST is not set'|'# CONFIG_SHIBA_UFS_HANDOFF is not set') exit 1 ;;
    esac
done </run/shiba-ufs-filesystem/kernel.config
test "$swap_symbols" = 1
test "$fs_symbols" = 1
test "$ro_symbols" = 1
test "$handoff_symbols" = 1
# Inactive dependency-gated symbols may be absent, but never active or repeated.
test "$raw_unset" -le 1
test "$block_unset" -le 1
test "$restore_unset" -le 1
gate=swap-state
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
gate=storage-mounts
while read -r source mountpoint type rest; do
    case "$type" in rootfs|tmpfs|devtmpfs|proc|sysfs|devpts|configfs) ;; *) exit 1 ;; esac
done </proc/mounts
gate=queue-limits
read -r max_hw <"$disk/queue/max_hw_sectors_kb"
read -r max_segments <"$disk/queue/max_segments"
read -r max_segment_size <"$disk/queue/max_segment_size"
for number in "$max_hw" "$max_segments" "$max_segment_size"; do
    case "$number" in ''|0*|*[!0-9]*) exit 1 ;; esac
    test "${#number}" -le 8
done
test "$max_hw" -ge 64
test "$max_segments" -ge 16
test "$max_segment_size" -ge 4096
printf '{"kind":"preflight","accepted":true}\n'
