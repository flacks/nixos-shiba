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

check_partition() {
    path=/sys/class/block/$1
    read -r start <"$path/start"
    read -r size <"$path/size"
    test "$start:$size" = "$2:$3" || fail "$1 extent"
    test "$(bb sed -n 's/^PARTNAME=//p' "$path/uevent")" = "$4" || fail "$1 label"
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
    check_partition sda13 1227824 131072 boot_a
    check_partition sda23 2082224 131072 boot_b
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

block_input() {
    input=/dev/$1
    IFS=: read -r major minor <"/sys/class/block/$1/dev"
    case "$major:$minor" in *[!0-9:]*|:*) fail "device number format" ;; esac
    identity=$(bb printf '%x:%x' "$major" "$minor")
    test -b "$input" && test "$(bb stat -c %t:%T "$input")" = "$identity" ||
        fail "capture device identity"
    printf '%s\n' "$input"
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
    input=$(block_input "$disk")
    bb mkdir "/run/gpt-rescue-$1-$2" || fail "capture copy already attempted"
    bb dd "if=$input" bs=4096 "skip=$offset" "count=$count" iflag=direct
}

calibration_row() {
    summary=$(bb dd "if=$input" bs=4096 "skip=$2" "count=$3" iflag=direct 2>"$records" |
        bb sha256sum) || fail "$1 direct digest"
    {
        IFS= read -r records_in
        IFS= read -r records_out
    } <"$records" || fail "$1 read accounting"
    test "$records_in" = "$3+0 records in" && test "$records_out" = "$3+0 records out" ||
        fail "$1 short read"
    digest=${summary%% *}
    case "$digest" in *[!0-9a-f]*) fail "$1 digest format" ;; esac
    test "${#digest}" = 64 && test "$summary" = "$digest  -" || fail "$1 digest format"
    printf '%s %s %s\n' "$1" "$(($3 * 4096))" "$digest"
}

calibration_digests() (
    set -o pipefail
    case "$1" in 1|2) ;; *) fail "unknown capture copy" ;; esac
    check_partition sda1 48 262144 persist
    check_partition sda5 298032 131072 efs
    check_partition sda6 429104 131072 efs_backup
    input=$(block_input sda)
    directory=/run/gpt-rescue-calibration-$1
    bb mkdir "$directory" || fail "calibration copy already attempted"
    records=$directory/records
    # Capture through a pipe and report only after all three ranges pass.
    report=$(
        calibration_row persist 6 32768
        calibration_row efs 37254 16384
        calibration_row efs_backup 53638 16384
    )
    printf '%s\n' "$report"
)

case "$#:${1:-}" in
    1:inventory) inventory ;;
    3:read) preflight; stream_read "$2" "$3" ;;
    2:calibration-digests) preflight; calibration_digests "$2" ;;
    *) fail "expected inventory, read <region> <copy> or calibration-digests <copy>" ;;
esac
