# Actual device/command adapter. Sourcing defines functions without operations.
rc_exec() {
    emit "SHIBA_RAM_CRYPTO_COMMAND tool=${1##*/}"
    bb timeout -s KILL 45 "$@"
}

ramcrypto_dev_number() (
    [ -b "$1" ] || return 1
    hex=$(bb stat -L -c '%t:%T' "$1") || return 1
    major=${hex%:*}; minor=${hex#*:}
    case "$major:$minor" in *[!0-9a-f:]*|:*|*:) return 1 ;; esac
    [ "${#major}" -le 8 ] && [ "${#minor}" -le 8 ] || return 1
    printf '%d:%d\n' "0x$major" "0x$minor"
)

ramcrypto_loop_ok() {
    ramcrypto_backing_ok "$rc_backing" &&
        [ "$(ramcrypto_dev_number "$rc_loop")" = 7:0 ] &&
        ramcrypto_loop_metadata_ok "$rc_backing" /sys/block/loop0
}

ramcrypto_map_absent() (
    [ ! -e "$rc_mapper" ] && [ ! -L "$rc_mapper" ] || return 1
    for path in /sys/block/dm-*; do
        [ -e "$path" ] || continue
        name=$(bb cat "$path/dm/name") || return 1
        [ "$name" != "$rc_name" ] || return 1
    done
)

ramcrypto_map_ok() {
    ramcrypto_loop_ok || return 1
    rc_map_dev=$(ramcrypto_dev_number "$rc_mapper") || return 1
    rc_map_sys=$(bb readlink -f "/sys/dev/block/$rc_map_dev") || return 1
    case "$rc_map_sys" in /sys/devices/virtual/block/dm-*) ;; *) return 1 ;; esac
    rc_map_index=${rc_map_sys##*/dm-}
    case "$rc_map_index" in ''|*[!0-9]*) return 1 ;; esac
    [ "${#rc_map_index}" -le 6 ] || return 1
    [ "$(bb cat "$rc_map_sys/dev")" = "$rc_map_dev" ] &&
        ramcrypto_map_metadata_ok "$rc_map_sys" "$rc_name" /sys/devices/virtual/block/loop0 || return 1
    rc_map_size=$(bb cat "$rc_map_sys/size") || return 1
    rc_map_status=$(rc_exec /bin/dmsetup status "$rc_name") || return 1
    ramcrypto_status_ok "$rc_map_status" "$rc_map_size"
}

ramcrypto_path_mount_absent() {
    bb awk -v path="$1" '$5 == path { count++ } END { exit count != 0 }' /proc/self/mountinfo
}
ramcrypto_mount_absent() { ramcrypto_path_mount_absent "$rc_mount"; }
ramcrypto_mount_ok() {
    ramcrypto_map_ok &&
        ramcrypto_mount_metadata_ok /proc/self/mountinfo "$rc_mount" "$rc_map_dev"
}
ramcrypto_work_mount_ok() {
    [ "$(bb stat -f -c %t "$rc_work")" = 1021994 ] || return 1
    bb awk -v path="$rc_work" '
        $5 == path {
            count++
            for (i=7; i<=NF; i++) if ($i=="-" && $(i+1)=="tmpfs" && $4=="/") valid++
        }
        END { exit !(count==1 && valid==1) }
    ' /proc/self/mountinfo
}

ramcrypto_ufs_ro() (
    for disk in sda sdb sdc sdd; do [ -r "/sys/class/block/$disk/ro" ] || return 1; done
    count=0
    for node in /sys/class/block/sd*; do
        [ -r "$node/ro" ] && [ "$(bb cat "$node/ro")" = 1 ] || return 1
        count=$((count+1))
    done
    [ "$count" = 66 ]
)

ramcrypto_preflight() {
    rc_preflight_gate=root-kernel
    [ "$(bb id -u)" = 0 ] && [ "$(bb uname -r)" = 7.3.0-rc7-shiba-crypto-ram1 ] || return 1
    rc_preflight_gate=pid1-parent
    ramcrypto_parent_is_pid1 || return 1
    rc_preflight_gate=watchdog-owner
    [ "$(bb readlink /proc/1/fd/3)" = /dev/watchdog0 ] &&
        bb grep -qx owner_pid=1 /run/watchdog/status &&
        bb grep -qx feeding=1 /run/watchdog/status || return 1
    rc_preflight_gate=watchdog-class
    for pair in state:active timeout:60 nowayout:1; do
        [ "$(bb cat "/sys/class/watchdog/watchdog0/${pair%:*}")" = "${pair#*:}" ] || return 1
    done
    rc_preflight_gate=ram-scratch
    case "$(bb stat -f -c %t /run)" in 1021994|858458f6) ;; *) return 1 ;; esac
    rc_preflight_gate=fresh-home
    [ ! -e "$rc_home" ] && [ ! -L "$rc_home" ] || return 1
    rc_preflight_gate=loop-device
    [ "$(ramcrypto_dev_number "$rc_loop")" = 7:0 ] &&
        [ "$(bb readlink -f /sys/dev/block/7:0)" = /sys/devices/virtual/block/loop0 ] || return 1
    rc_preflight_gate=loop-unused
    [ ! -e /sys/block/loop0/loop/backing_file ] || return 1
    rc_preflight_gate=mapper-unused
    ramcrypto_map_absent || return 1
    rc_preflight_gate=ufs-read-only
    ramcrypto_ufs_ro
}

ramcrypto_prepare() {
    bb mkdir "$rc_work" "$rc_mount" || return 1
    rc_exec /bin/busybox mount -t tmpfs -o size=128m,mode=0700,nodev,nosuid,noexec tmpfs "$rc_work" || return 1
    ramcrypto_work_mount_ok || return 1
    # The mount is fresh/private; noclobber additionally refuses an existing name.
    (set -C; : >"$rc_backing") || return 1
    rc_exec /bin/busybox dd if=/dev/zero "of=$rc_backing" bs=1048576 count=64 || return 1
    ramcrypto_backing_ok "$rc_backing" || return 1
    printf 'shiba-public-disposable-fixture-v1\n' >"$rc_home/key" || return 1
    printf 'shiba-public-wrong-fixture-v1\n' >"$rc_home/wrong" || return 1
    : >"$rc_home/payload" || return 1
    rc_payload_rows=0
    while [ "$rc_payload_rows" -lt 4096 ]; do
        printf 'SHIBA_RAM_CRYPTO_PUBLIC_FIXTURE_v1\n' >>"$rc_home/payload" || return 1
        rc_payload_rows=$((rc_payload_rows+1))
    done
    rc_exec /bin/busybox losetup "$rc_loop" "$rc_backing" || return 1
    ramcrypto_loop_ok
}

ramcrypto_cleanup() {
    # Commands return in the foreground. An unknown/changed resource causes a
    # failed cleanup record, not an unmount/close/detach of another owner's data.
    if ! ramcrypto_mount_absent; then
        ramcrypto_mount_ok && rc_exec /bin/busybox umount "$rc_mount" && ramcrypto_mount_absent || return 1
    fi
    if ! ramcrypto_map_absent; then
        ramcrypto_map_ok && rc_exec /bin/cryptsetup close "$rc_name" && ramcrypto_map_absent || return 1
    fi
    if [ -e /sys/block/loop0/loop/backing_file ]; then
        ramcrypto_loop_ok && rc_exec /bin/busybox losetup -d "$rc_loop" || return 1
        [ ! -e /sys/block/loop0/loop/backing_file ] || return 1
    fi
    if ! ramcrypto_path_mount_absent "$rc_work"; then
        ramcrypto_work_mount_ok && rc_exec /bin/busybox umount "$rc_work" &&
            ramcrypto_path_mount_absent "$rc_work" || return 1
    fi
    # Unmount drops the entire owned tmpfs; no recursive deletion is needed.
    for directory in "$rc_work" "$rc_mount"; do
        [ ! -d "$directory" ] || bb rmdir "$directory" || return 1
    done
}

ramcrypto_main() {
    readonly rc_home=/run/shiba-crypto-ram rc_work=/run/shiba-crypto-ram/work
    readonly rc_backing=/run/shiba-crypto-ram/work/backing.luks rc_mount=/run/shiba-crypto-ram/mnt
    readonly rc_loop=/dev/loop0 rc_mapper=/dev/mapper/shiba-ram-crypto-80 rc_name=shiba-ram-crypto-80
    ramcrypto_preflight || { printf 'SHIBA_RAM_CRYPTO_REFUSED gate=%s\n' "$rc_preflight_gate" >&2; return 78; }
    bb mkdir "$rc_home" || return 78
    # Signals cannot publish retirement while a foreground child is outstanding.
    trap '' HUP INT TERM
    emit 'SHIBA_RAM_CRYPTO_STARTED trial=mainline-ram-crypto-80'
    rc_preparation=1; rc_transaction=-1; rc_cleanup=1; rc_after=1
    if ramcrypto_prepare; then
        rc_preparation=0
        ramcrypto_transaction; rc_transaction=$?
    fi
    ramcrypto_cleanup; rc_cleanup=$?
    ramcrypto_ufs_ro; rc_after=$?
    rc_accepted=false
    if [ "$rc_preparation:$rc_transaction:$rc_cleanup:$rc_after" = 0:0:0:0 ]; then rc_accepted=true; fi
    printf '{"trial":"mainline-ram-crypto-80","preparation_exit":%d,"transaction_exit":%d,"cleanup_exit":%d,"after_exit":%d,"accepted":%s}\n' \
        "$rc_preparation" "$rc_transaction" "$rc_cleanup" "$rc_after" "$rc_accepted" >"$rc_home/result.tmp" || return 1
    bb mv "$rc_home/result.tmp" "$rc_home/result.json" || return 1
    emit "SHIBA_RAM_CRYPTO_COMPLETE trial=mainline-ram-crypto-80 accepted=$rc_accepted preparation=$rc_preparation transaction=$rc_transaction cleanup=$rc_cleanup after=$rc_after"
    [ "$rc_accepted" = true ]
}
