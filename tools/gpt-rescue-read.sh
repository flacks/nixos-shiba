#!/bin/busybox sh
# Read GPT and boot partitions from the intact layout. Bulk data goes to stdout.
set -eu
umask 077
export PATH=/bin LC_ALL=C
exec 3>&-
bb() { /bin/busybox "$@"; }

fail() {
    printf 'GPT rescue read refused: %s\n' "$1" >&2
    exit 1
}

check_luns() {
    lun=0
    for disk in sda sdb sdc sdd; do
        path=/sys/class/block/$disk
        read -r logical <"$path/queue/logical_block_size"
        read -r physical <"$path/queue/physical_block_size"
        test "$logical:$physical" = 4096:4096 || fail "$disk block size"
        ancestor=$(bb readlink -f "$path/device")
        hctl=${ancestor##*/}
        case "$hctl" in [0-9]*:0:0:"$lun") ;; *) fail "$disk LUN" ;; esac
        while test ! -e "$ancestor/of_node"; do
            ancestor=${ancestor%/*}
            test -n "$ancestor" || fail "$disk controller path"
        done
        test "$(bb readlink -f "$ancestor/of_node")" = /sys/firmware/devicetree/base/shiba-ufs-handoff/ufs@13200000 ||
            fail "$disk controller node"
        test "$(bb readlink -f "$ancestor/driver")" = /sys/bus/platform/drivers/exynos-ufshc ||
            fail "$disk controller driver"
        if test "$lun" = 0; then
            control=/sys/class/scsi_disk/$hctl
            read -r grant <"$control/shiba_gpt_rollback"
            test "$grant" = 0 || fail "rollback grant is armed"
            for name in shiba_gpt_repair shiba_gpt_write shiba_root_write; do
                test ! -e "$control/$name" || fail "unexpected grant $name"
            done
        fi
        lun=$((lun+1))
    done
}

check_backup_partition() {
    path=/sys/class/block/$1
    read -r start <"$path/start"
    read -r size <"$path/size"
    test "$start:$size" = "$2:131072" || fail "$1 extent"
    test "$(bb sed -n 's/^PARTNAME=//p' "$path/uevent")" = "$3" || fail "$1 label"
}

check_map() {
    disks=0
    parts=0
    for path in /sys/class/block/*; do
        case "${path##*/}" in sd[a-d]|sd[a-d][0-9]*) ;; *) fail "unexpected block device" ;; esac
        read -r ro <"$path/ro"
        test "$ro" = 1 || fail "${path##*/} is writable"
        if test -e "$path/partition"; then
            parts=$((parts+1))
        else
            disks=$((disks+1))
        fi
    done
    test "$disks:$parts" = 4:62 || fail "unexpected disk or partition count"
    read -r size </sys/class/block/sda/size
    test "$size" = 499490816 || fail "LUN 0 capacity"
    check_backup_partition sda13 1227824 boot_a
    check_backup_partition sda23 2082224 boot_b
    test ! -e /sys/class/block/sda35 || fail "expected original layout"
}

preflight() {
    test "$(bb id -u)" = 0 || fail "root required"
    test "$(bb uname -r)" = 7.3.0-rc7-shiba-gpt-rollback1 || fail "kernel release"
    IFS= read -r line </proc/cmdline
    case " $line " in *" gpt "*) ;; *) fail "GPT fallback disabled" ;; esac
    case " $line " in *" shiba_trial=mainline-gpt-rescue-v1 "*) ;; *) fail "boot trial" ;; esac
    case "$(bb stat -f -c %t /run)" in 1021994|858458f6) ;; *) fail "RAM workspace" ;; esac
    test ! -e /proc/swaps || fail "unexpected swap table"
    while IFS=' ' read -r mount_id parent_id devt rest; do
        case "$devt" in 8:*|259:*) fail "physical device mounted" ;; esac
    done </proc/self/mountinfo
    check_map
    check_luns
}

inventory() {
    preflight
    printf 'SHIBA_GPT_RESCUE trial=mainline-gpt-rescue-v1 release=7.3.0-rc7-shiba-gpt-rollback1 grant=0\n'
    for path in /sys/class/block/*; do
        read -r ro <"$path/ro"
        read -r size <"$path/size"
        start=0
        name=-
        if test -e "$path/partition"; then
            read -r start <"$path/start"
            name=$(bb sed -n 's/^PARTNAME=//p' "$path/uevent")
            case "$name" in ''|*[!a-zA-Z0-9_.-]*) fail "partition label format" ;; esac
        fi
        printf '%s %s %s %s %s\n' "${path##*/}" "$ro" "$start" "$size" "$name"
    done
}

stream_read() {
    case "$1" in
        gpt-primary) disk=sda; offset=0; count=6 ;;
        gpt-backup) disk=sda; offset=62436347; count=5 ;;
        boot-a) disk=sda13; offset=0; count=16384 ;;
        boot-b) disk=sda23; offset=0; count=16384 ;;
        *) fail "unknown capture region" ;;
    esac
    case "$2" in 1|2) ;; *) fail "unknown capture copy" ;; esac
    # Shell functions are not local by default. Validate before selecting paths.
    input=/dev/$disk
    IFS=: read -r major minor <"/sys/class/block/$disk/dev"
    case "$major:$minor" in *[!0-9:]*|:*) fail "device number format" ;; esac
    identity=$(bb printf '%x:%x' "$major" "$minor")
    test -b "$input" && test "$(bb stat -c %t:%T "$input")" = "$identity" ||
        fail "capture device identity"
    bb mkdir "/run/gpt-rescue-$1-$2" || fail "capture copy already attempted"
    bb dd "if=$input" bs=4096 "skip=$offset" "count=$count" iflag=direct
}

case "$#:${1:-}" in
    1:inventory) inventory ;;
    3:read) preflight; stream_read "$2" "$3" ;;
    *) fail "expected inventory or read <region> <copy>" ;;
esac
