# Sourced physical-filesystem adapter. Definitions have no side effects.
fc_exec() {
    emit "SHIBA_UFS_FILESYSTEM_COMMAND tool=${1##*/}"
    # Wait for the foreground command; never timeout, kill or retry physical I/O.
    "$@"
}

fscrypto_dev_number() (
    [ -b "$1" ] || return 1
    hex=$(bb stat -L -c '%t:%T' "$1") || return 1
    major=${hex%:*}; minor=${hex#*:}
    case "$major:$minor" in *[!0-9a-f:]*|:*|*:) return 1 ;; esac
    [ "${#major}" -le 8 ] && [ "${#minor}" -le 8 ] || return 1
    printf '%d:%d\n' "0x$major" "0x$minor"
)

fscrypto_target_ok() {
    fc_target_dev=$(fscrypto_dev_number "$fc_target") || return 1
    [ "$fc_target_dev" = 8:13 ] &&
        fscrypto_target_metadata_ok /sys/class/block/sda13 /sys/class/block/sda
}

fscrypto_map_absent() (
    [ ! -e "$fc_mapper" ] && [ ! -L "$fc_mapper" ] || return 1
    for path in /sys/block/dm-*; do
        [ -e "$path" ] || continue
        name=$(bb cat "$path/dm/name") || return 1
        [ "$name" != "$fc_name" ] || return 1
    done
)

fscrypto_map_ok() {
    fscrypto_target_ok || return 1
    fc_map_dev=$(fscrypto_dev_number "$fc_mapper") || return 1
    fc_map_sys=$(bb readlink -f "/sys/dev/block/$fc_map_dev") || return 1
    case "$fc_map_sys" in /sys/devices/virtual/block/dm-*) ;; *) return 1 ;; esac
    fc_map_index=${fc_map_sys##*/dm-}
    case "$fc_map_index" in ''|*[!0-9]*) return 1 ;; esac
    [ "${#fc_map_index}" -le 6 ] || return 1
    fc_slave=$(bb readlink -f /sys/class/block/sda13) || return 1
    fscrypto_read_equals "$fc_map_sys/dev" "$fc_map_dev" &&
        fscrypto_map_metadata_ok "$fc_map_sys" "$fc_name" "$fc_slave" || return 1
    fc_map_size=$(bb cat "$fc_map_sys/size") || return 1
    fc_map_status=$(fc_exec /bin/dmsetup status "$fc_name") || return 1
    fscrypto_status_ok "$fc_map_status" "$fc_map_size"
}

fscrypto_path_mount_absent() {
    bb awk -v path="$1" '$5 == path { count++ } END { exit count != 0 }' /proc/self/mountinfo
}

fscrypto_mount_absent() { fscrypto_path_mount_absent "$fc_mount"; }

fscrypto_mount_ok() {
    fscrypto_map_ok &&
        fscrypto_mount_metadata_ok /proc/self/mountinfo "$fc_mount" "$fc_map_dev"
}

fscrypto_work_mount_ok() {
    fc_work_type=$(bb stat -f -c %t "$fc_work") || return 1
    [ "$fc_work_type" = 1021994 ] || return 1
    bb awk -v path="$fc_work" '
        $5 == path {
            count++
            for (i=7; i<=NF; i++) if ($i=="-" && $(i+1)=="tmpfs" && $4=="/") valid++
        }
        END { exit !(count==1 && valid==1) }
    ' /proc/self/mountinfo
}

fscrypto_preflight() {
    fc_preflight_gate=root-kernel
    fc_uid=$(bb id -u) && fc_release=$(bb uname -r) || return 1
    [ "$fc_uid" = 0 ] && [ "$fc_release" = 7.3.0-rc7-shiba-ufs-fs1 ] || return 1
    fc_preflight_gate=pid1-parent
    fscrypto_parent_is_pid1 || return 1
    fc_preflight_gate=watchdog-owner
    fc_fd=$(bb readlink /proc/1/fd/3) || return 1
    [ "$fc_fd" = /dev/watchdog0 ] &&
        bb grep -qx owner_pid=1 /run/watchdog/status &&
        bb grep -qx feeding=1 /run/watchdog/status || return 1
    fc_preflight_gate=watchdog-class
    for pair in state:active timeout:60 nowayout:1; do
        fscrypto_read_equals "/sys/class/watchdog/watchdog0/${pair%:*}" "${pair#*:}" || return 1
    done
    fc_preflight_gate=ram-scratch
    fc_run_type=$(bb stat -f -c %t /run) || return 1
    case "$fc_run_type" in 1021994|858458f6) ;; *) return 1 ;; esac
    fc_preflight_gate=fresh-home
    [ ! -e "$fc_home" ] && [ ! -L "$fc_home" ] || return 1
    fc_preflight_gate=mapper-unused
    fscrypto_map_absent
}

fscrypto_full_hash() {
    fc_last_sha=
    [ "$#" = 1 ] || return 1
    case "$1" in before|after) ;; *) return 1 ;; esac
    fscrypto_target_ok && fscrypto_map_absent && fscrypto_mount_absent &&
        fscrypto_work_mount_ok || return 1
    fc_exec /bin/sh /libexec/ufs-filesystem-preflight.sh || return 1
    fc_image=$fc_work/$1.full
    (set -C; : >"$fc_image") || return 1
    fc_exec /bin/busybox dd "if=$fc_target" "of=$fc_image" bs=4096 count=16384 iflag=direct || return 1
    fscrypto_image_file_ok "$fc_image" || return 1
    fc_candidate_sha=$(bb sha256sum "$fc_image") || return 1
    fc_candidate_sha=${fc_candidate_sha%% *}
    case "$fc_candidate_sha" in *[!0-9a-f]*) return 1 ;; esac
    [ "${#fc_candidate_sha}" = 64 ] || return 1
    fc_last_sha=$fc_candidate_sha
}

fscrypto_prepare() {
    bb mkdir "$fc_work" "$fc_mount" || return 1
    fc_exec /bin/busybox mount -t tmpfs -o size=128m,mode=0700,nodev,nosuid,noexec tmpfs "$fc_work" || return 1
    fscrypto_work_mount_ok || return 1
    printf 'shiba-public-disposable-fixture-v1\n' >"$fc_home/key" || return 1
    printf 'shiba-public-wrong-fixture-v1\n' >"$fc_home/wrong" || return 1
    : >"$fc_home/payload" || return 1
    fc_payload_rows=0
    while [ "$fc_payload_rows" -lt 4096 ]; do
        printf 'SHIBA_RAM_CRYPTO_PUBLIC_FIXTURE_v1\n' >>"$fc_home/payload" || return 1
        fc_payload_rows=$((fc_payload_rows+1))
    done
    fscrypto_full_hash before || return 1
    [ "$fc_last_sha" = 1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478 ] || return 1
    # Durable originals remain off-device; remove only this verified RAM readback.
    bb rm "$fc_work/before.full" || return 1
    fc_before_verified=1
}

fscrypto_can_format() {
    [ "$fc_before_verified" = 1 ] && fscrypto_target_ok &&
        fscrypto_map_absent && fscrypto_mount_absent && fscrypto_work_mount_ok || return 1
    fc_exec /bin/sh /libexec/ufs-filesystem-preflight.sh || return 1
    # Only initial format admission has an age cutoff. Cleanup/checkpoint reads
    # must still be attempted after a format has possibly changed the target.
    read -r fc_uptime fc_unused </proc/uptime || return 1
    fc_seconds=${fc_uptime%%.*}
    case "$fc_seconds" in ''|*[!0-9]*) return 1 ;; 0) ;; 0*) return 1 ;; esac
    [ "${#fc_seconds}" -le 8 ] && [ "$fc_seconds" -lt 600 ]
}

fscrypto_cleanup() {
    if ! fscrypto_mount_absent; then
        fscrypto_mount_ok && fc_exec /bin/busybox umount "$fc_mount" && fscrypto_mount_absent || return 1
    fi
    if ! fscrypto_map_absent; then
        fscrypto_map_ok && fc_exec /bin/cryptsetup close "$fc_name" && fscrypto_map_absent || return 1
    fi
}

fscrypto_main() {
    readonly fc_home=/run/shiba-ufs-filesystem fc_work=/run/shiba-ufs-filesystem/work
    readonly fc_mount=/run/shiba-ufs-filesystem/mnt fc_target=/dev/sda13
    readonly fc_mapper=/dev/mapper/shiba-ufs-filesystem-v1 fc_name=shiba-ufs-filesystem-v1
    fscrypto_preflight || { printf 'SHIBA_UFS_FILESYSTEM_REFUSED gate=%s\n' "$fc_preflight_gate" >&2; return 78; }
    bb mkdir "$fc_home" || return 78
    # Do not publish retirement while a foreground child can still be active.
    trap '' HUP INT TERM
    fc_before_verified=0; fc_format_attempted=0
    fc_preparation=1; fc_transaction=-1; fc_cleanup=1; fc_flush=-1; fc_after=-1
    fc_after_sha=
    emit 'SHIBA_UFS_FILESYSTEM_STARTED trial=mainline-ufs-filesystem-v1'
    if fscrypto_prepare; then
        fc_preparation=0
        fscrypto_transaction; fc_transaction=$?
    fi
    fscrypto_cleanup; fc_cleanup=$?
    if [ "$fc_format_attempted:$fc_cleanup" = 1:0 ]; then
        fc_exec /bin/shiba-ufs-fs-flush >"$fc_home/flush.jsonl"; fc_flush=$?
        if [ "$fc_flush" = 0 ] && fscrypto_full_hash after; then
            fc_after=0; fc_after_sha=$fc_last_sha
            printf '%s\n' "$fc_after_sha" >"$fc_home/ciphertext.sha256" || fc_after=1
            bb chmod 0400 "$fc_home/ciphertext.sha256" || fc_after=1
        else fc_after=1; fi
    fi
    fc_accepted=false
    if [ "$fc_preparation:$fc_transaction:$fc_cleanup:$fc_flush:$fc_after" = 0:0:0:0:0 ]; then fc_accepted=true; fi
    printf '{"trial":"mainline-ufs-filesystem-v1","preparation_exit":%d,"transaction_exit":%d,"cleanup_exit":%d,"format_attempted":%d,"flush_exit":%d,"after_exit":%d,"ciphertext_sha256":"%s","restoration_required":%s,"accepted":%s}\n'         "$fc_preparation" "$fc_transaction" "$fc_cleanup" "$fc_format_attempted" "$fc_flush" "$fc_after" "$fc_after_sha"         "$( [ "$fc_format_attempted" = 1 ] && echo true || echo false )" "$fc_accepted" >"$fc_home/result.tmp" || return 1
    bb mv "$fc_home/result.tmp" "$fc_home/result.json" || return 1
    emit "SHIBA_UFS_FILESYSTEM_COMPLETE accepted=$fc_accepted format_attempted=$fc_format_attempted cleanup=$fc_cleanup flush=$fc_flush after=$fc_after"
    [ "$fc_accepted" = true ]
}
