# Sourced one-use worker and device adapter. Definitions perform no I/O.
ufs_reopen_sha_valid() {
    [ "$#" = 1 ] || return 1
    case "$1" in ''|*[!0-9a-f]*) return 1 ;; esac
    [ "${#1}" = 64 ]
}

ufs_reopen_paths() {
    readonly ur_sys=/sys ur_proc=/proc ur_run=/run ur_dev=/dev
    readonly ur_home=/run/shiba-ufs-reopen ur_work=/run/shiba-ufs-reopen/work
    readonly ur_mount=/run/shiba-ufs-reopen/mnt ur_restore=/run/ufs-image-restore
    readonly ur_target=/dev/sda13 ur_mapper=/dev/mapper/shiba-ufs-reopen-v1
    readonly ur_name=shiba-ufs-reopen-v1
    readonly ur_expected="${SHIBA_UFS_REOPEN_CIPHERTEXT_SHA256:-}"
}

ur_exec() {
    [ "$#" -gt 0 ] || return 1
    emit "SHIBA_UFS_REOPEN_COMMAND tool=${1##*/}"
    # Foreground wait only: no timeout, kill or retry of device I/O.
    "$@"
}

ufs_reopen_prepare() {
    [ "$#" = 0 ] || return 1
    ufs_reopen_restore_idle && ufs_reopen_target_ok || return 1
    bb mkdir "$ur_work" "$ur_mount" || return 1
    ur_exec /bin/busybox mount -t tmpfs -o size=128m,mode=0700,nodev,nosuid,noexec tmpfs "$ur_work" || return 1
    ufs_reopen_work_mount_ok || return 1
    (set -C
        printf 'shiba-public-disposable-fixture-v1\n' >"$ur_home/key" &&
        printf 'shiba-public-wrong-fixture-v1\n' >"$ur_home/wrong" &&
        : >"$ur_home/payload"
    ) || return 1
    ur_rows=0
    while [ "$ur_rows" -lt 4096 ]; do
        printf 'SHIBA_RAM_CRYPTO_PUBLIC_FIXTURE_v1\n' >>"$ur_home/payload" || return 1
        ur_rows=$((ur_rows+1))
    done
    bb chmod 0400 "$ur_home/key" "$ur_home/wrong" "$ur_home/payload"
}

ufs_reopen_tmpfs_ok() {
    [ "$#" = 1 ] && [ -d "$1" ] && [ ! -L "$1" ] || return 1
    ur_meta=$(bb stat -c '%u:%a' "$1") || return 1
    [ "$ur_meta" = 0:700 ] || return 1
    ur_fstype=$(bb stat -f -c %t "$1") || return 1
    [ "$ur_fstype" = 1021994 ] || return 1
    bb awk -v path="$1" '
        $5==path {
            count++; separator=0; separators=0
            for (i=7; i<=NF; i++) if ($i=="-") { separator=i; separators++ }
            if (separators==1 && NF==separator+3 && $(separator+1)=="tmpfs" && $4=="/" &&
                $6 ~ /(^|,)rw(,|$)/ && $6 !~ /(^|,)ro(,|$)/ &&
                $6 ~ /(^|,)nodev(,|$)/ && $6 ~ /(^|,)nosuid(,|$)/ && $6 ~ /(^|,)noexec(,|$)/ &&
                $(separator+3) ~ /(^|,)rw(,|$)/ && $(separator+3) !~ /(^|,)ro(,|$)/) valid++
        }
        END { exit !(count==1 && valid==1) }
    ' "$ur_proc/self/mountinfo"
}

ufs_reopen_restore_idle() {
    ufs_reopen_tmpfs_ok "$ur_restore" || return 1
    for ur_file in receive-once boot-a.incoming boot-a.original ciphertext.incoming ciphertext.sha256 ready.incoming ready; do
        [ ! -e "$ur_restore/$ur_file" ] && [ ! -L "$ur_restore/$ur_file" ] || return 1
    done
}

ufs_reopen_gate() {
    ur_gate=root-kernel
    ur_uid=$(bb id -u) && ur_release=$(bb uname -r) || return 1
    [ "$ur_uid" = 0 ] && [ "$ur_release" = 7.3.0-rc7-shiba-ufs-restore1 ] &&
        [ "${SHIBA_DEBUG_TRIAL:-}" = mainline-ufs-image-restore-v1 ] || return 1
    ur_gate=ram-runtime
    ur_ram=$(bb stat -f -c %t "$ur_run") || return 1
    case "$ur_ram" in 1021994|858458f6) ;; *) return 1 ;; esac
    [ ! -e "$ur_home" ] && [ ! -L "$ur_home" ] || return 1
    ur_gate=unused-mapping
    ufs_reopen_map_absent && ufs_reopen_mount_absent || return 1
    ur_gate=restore-idle
    ufs_reopen_restore_idle || return 1
    ur_gate=watchdog-owner
    ur_fd=$(bb readlink "$ur_proc/1/fd/3") || return 1
    [ "$ur_fd" = /dev/watchdog0 ] || return 1
    bb awk -F= '
        { key=tolower($1); gsub(/[ \t]/,"",key) }
        key=="owner_pid" { owner++; if ($0=="owner_pid=1") owner_ok++ }
        key=="owned" { owned++; if ($0=="owned=1") owned_ok++ }
        key=="feeding" { feeding++; if ($0=="feeding=1") feeding_ok++ }
        END { exit !(owner==1 && owner_ok==1 && owned==1 && owned_ok==1 && feeding==1 && feeding_ok==1) }
    ' "$ur_run/watchdog/status" || return 1
    ufs_reopen_read_equals "$ur_sys/class/watchdog/watchdog0/state" active &&
        ufs_reopen_read_equals "$ur_sys/class/watchdog/watchdog0/timeout" 60 &&
        ufs_reopen_read_equals "$ur_sys/class/watchdog/watchdog0/nowayout" 1 || return 1
    ur_gate=age
    read -r ur_uptime ur_unused <"$ur_proc/uptime" || return 1
    case "$ur_uptime" in *.*) ;; *) return 1 ;; esac
    ur_seconds=${ur_uptime%%.*}; ur_fraction=${ur_uptime#*.}
    case "$ur_seconds" in ''|*[!0-9]*) return 1 ;; esac
    case "$ur_fraction" in ''|*[!0-9]*) return 1 ;; esac
    case "$ur_seconds" in 0) ;; 0*) return 1 ;; esac
    [ "${#ur_seconds}" -le 8 ] && [ "$ur_seconds" -lt 240 ]
}

ufs_reopen_dev_number() (
    [ "$#" = 1 ] && [ -b "$1" ] || return 1
    hex=$(bb stat -L -c '%t:%T' "$1") || return 1
    major=${hex%:*}; minor=${hex#*:}
    case "$major:$minor" in *[!0-9a-f:]*|:*|*:) return 1 ;; esac
    [ "${#major}" -le 8 ] && [ "${#minor}" -le 8 ] || return 1
    printf '%d:%d\n' "0x$major" "0x$minor"
)

ufs_reopen_target_ok() {
    ur_target_dev=$(ufs_reopen_dev_number "$ur_target") || return 1
    [ "$ur_target_dev" = 8:13 ] &&
        ufs_reopen_target_metadata_ok "$ur_sys/class/block/sda13" "$ur_sys/class/block/sda"
}

ufs_reopen_map_absent() (
    [ ! -e "$ur_mapper" ] && [ ! -L "$ur_mapper" ] || return 1
    for path in "$ur_sys"/block/dm-*; do
        [ -e "$path" ] || continue
        name=$(bb cat "$path/dm/name") || return 1
        [ "$name" != "$ur_name" ] || return 1
    done
)

ufs_reopen_map_ok() {
    ufs_reopen_target_ok || return 1
    ur_map_dev=$(ufs_reopen_dev_number "$ur_mapper") || return 1
    ur_map_sys=$(bb readlink -f "$ur_sys/dev/block/$ur_map_dev") || return 1
    case "$ur_map_sys" in "$ur_sys/devices/virtual/block/dm-"*) ;; *) return 1 ;; esac
    ur_map_index=${ur_map_sys##*/dm-}
    case "$ur_map_index" in ''|*[!0-9]*) return 1 ;; esac
    [ "${#ur_map_index}" -le 6 ] || return 1
    ur_slave=$(bb readlink -f "$ur_sys/class/block/sda13") || return 1
    ufs_reopen_read_equals "$ur_map_sys/dev" "$ur_map_dev" &&
        ufs_reopen_map_metadata_ok "$ur_map_sys" "$ur_name" "$ur_slave" || return 1
    ur_map_size=$(bb cat "$ur_map_sys/size") || return 1
    ur_status=$(ur_exec /bin/dmsetup status "$ur_name") || return 1
    ufs_reopen_status_ok "$ur_status" "$ur_map_size"
}

ufs_reopen_path_mount_absent() {
    [ "$#" = 1 ] || return 1
    bb awk -v path="$1" '$5==path { count++ } END { exit count!=0 }' "$ur_proc/self/mountinfo"
}

ufs_reopen_mount_absent() {
    ufs_reopen_path_mount_absent "$ur_mount"
}

ufs_reopen_mount_ok() {
    ufs_reopen_map_ok &&
        ufs_reopen_mount_metadata_ok "$ur_proc/self/mountinfo" "$ur_mount" "$ur_map_dev"
}

ufs_reopen_cleanup() {
    ur_closed=0
    ufs_reopen_target_ok || return 1
    # Matching metadata is not ownership. No map-changing command was admitted
    # before a preparation/hash refusal, so leave any later occupant alone.
    if [ "$ur_crypto_attempted" = 0 ]; then
        ufs_reopen_mount_absent && ufs_reopen_map_absent || return 1
        ur_closed=1
        return 0
    fi
    if ! ufs_reopen_mount_absent; then
        ufs_reopen_mount_ok && ur_exec /bin/busybox umount "$ur_mount" &&
            ufs_reopen_mount_absent || return 1
    fi
    if ! ufs_reopen_map_absent; then
        ufs_reopen_map_ok && ur_exec /bin/cryptsetup close "$ur_name" &&
            ufs_reopen_map_absent || return 1
    fi
    ufs_reopen_target_ok && ufs_reopen_mount_absent && ufs_reopen_map_absent || return 1
    ur_closed=1
}

ufs_reopen_work_mount_ok() {
    ufs_reopen_tmpfs_ok "$ur_work"
}

ufs_reopen_work_cleanup() {
    if ufs_reopen_path_mount_absent "$ur_work"; then return 0; fi
    ufs_reopen_work_mount_ok && ur_exec /bin/busybox umount "$ur_work" &&
        ufs_reopen_path_mount_absent "$ur_work"
}

ufs_reopen_image_file_ok() {
    [ "$#" = 1 ] && [ -f "$1" ] && [ ! -L "$1" ] || return 1
    ur_image_fs=$(bb stat -f -c %t "$1") || return 1
    [ "$ur_image_fs" = 1021994 ] || return 1
    ur_image_owner=$(bb id -u) || return 1
    ur_image_meta=$(bb stat -c '%u:%a:%h:%s' "$1") || return 1
    [ "$ur_image_meta" = "$ur_image_owner:600:1:67108864" ]
}

ufs_reopen_hash() {
    ur_last_sha=
    [ "$#" = 1 ] || return 1
    case "$1" in before|after) ;; *) return 1 ;; esac
    ufs_reopen_target_ok && ufs_reopen_map_absent && ufs_reopen_mount_absent &&
        ufs_reopen_work_mount_ok && ufs_reopen_restore_idle || return 1
    ur_exec /bin/sh /libexec/ufs-image-restore-preflight.sh || return 1
    ur_image=$ur_work/$1.full
    (set -C; : >"$ur_image") || return 1
    ur_exec /bin/busybox dd "if=$ur_target" "of=$ur_image" bs=4096 count=16384 iflag=direct || return 1
    ufs_reopen_image_file_ok "$ur_image" || return 1
    ur_candidate=$(bb sha256sum "$ur_image") || return 1
    ur_candidate=${ur_candidate%% *}
    ufs_reopen_sha_valid "$ur_candidate" || return 1
    ur_exec /bin/busybox rm "$ur_image" || return 1
    ur_last_sha=$ur_candidate
}

ufs_reopen_claim() {
    IFS= read -r ur_stat <"/proc/$$/stat" || return 1
    [ "${#ur_stat}" -le 4096 ] || return 1
    case "$ur_stat" in "$$ ("*") "*) ;; *) return 1 ;; esac
    ur_stat_tail=${ur_stat##*) }
    ur_start_tick=$(
        IFS=' '; set -f; set -- $ur_stat_tail
        [ "$#" -ge 20 ] || exit 1
        shift 19
        case "$1" in ''|0*|*[!0-9]*) exit 1 ;; esac
        printf '%s\n' "$1"
    ) || return 1
    (set -C; printf '{"kind":"ufs-reopen-claim","worker_pid":%d,"start_tick":"%s","expected_sha256":"%s"}\n' \
        "$$" "$ur_start_tick" "$ur_expected" >"$ur_home/claim.json") || return 1
    bb chmod 0400 "$ur_home/claim.json"
}

ufs_reopen_publish() {
    (set -C; : >"$ur_home/result.tmp") || return 1
    printf '{"kind":"ufs-reopen","trial":"mainline-ufs-image-restore-v1","worker_pid":%d,"start_tick":"%s","preparation_exit":%d,"before_exit":%d,"transaction_exit":%d,"cleanup_exit":%d,"after_exit":%d,"work_cleanup_exit":%d,"wrong_key_rejected":%d,"unlocked":%d,"fsck_ok":%d,"payload_matches":%d,"mapping_closed":%d,"expected_sha256":"%s","before_sha256":"%s","after_sha256":"%s","write_commands":0,"ciphertext_unchanged":%s,"accepted":%s}\n' \
        "$$" "$ur_start_tick" "$ur_preparation" "$ur_before" "$ur_transaction" "$ur_cleanup" \
        "$ur_after" "$ur_work_cleanup" "$ur_wrong_rejected" "$ur_unlocked" "$ur_fsck_ok" \
        "$ur_payload_match" "$ur_closed" "$ur_expected" "$ur_before_sha" "$ur_after_sha" \
        "$ur_unchanged" "$ur_accepted" >"$ur_home/result.tmp" || return 1
    bb chmod 0400 "$ur_home/result.tmp" && bb mv "$ur_home/result.tmp" "$ur_home/result.json"
}

ufs_reopen_main() {
    [ "$#" = 0 ] || return 64
    umask 077
    ufs_reopen_paths || return 78
    ufs_reopen_sha_valid "$ur_expected" && ufs_reopen_gate || return 78
    # mkdir consumes the sole local attempt before any target I/O. A failed
    # claim or later command never removes this admission marker.
    bb mkdir "$ur_home" || return 78
    ufs_reopen_claim || return 78
    trap '' HUP INT TERM
    ur_preparation=1; ur_before=-1; ur_transaction=-1
    ur_cleanup=1; ur_after=-1; ur_work_cleanup=1
    ur_wrong_rejected=0; ur_unlocked=0; ur_fsck_ok=0
    ur_payload_match=0; ur_closed=0
    ur_crypto_attempted=0
    ur_before_sha=; ur_after_sha=; ur_last_sha=
    if ufs_reopen_prepare; then
        ur_preparation=0
        if ufs_reopen_hash before; then
            if ufs_reopen_sha_valid "$ur_last_sha"; then ur_before_sha=$ur_last_sha; fi
            if [ "$ur_before_sha" = "$ur_expected" ]; then
                ur_before=0
                if ufs_reopen_transaction; then ur_transaction=0; else ur_transaction=$?; fi
            else ur_before=1; fi
        else ur_before=$?; fi
    else ur_preparation=$?; fi
    # Foreground cleanup is attempted even after partial preparation or unlock.
    ur_closed=0
    if ufs_reopen_cleanup; then ur_cleanup=0; else ur_cleanup=$?; fi
    if [ "$ur_cleanup:$ur_before" = 0:0 ]; then
        ur_last_sha=
        if ufs_reopen_hash after; then
            if ufs_reopen_sha_valid "$ur_last_sha"; then ur_after_sha=$ur_last_sha; fi
            if [ "$ur_after_sha" = "$ur_expected" ]; then ur_after=0; else ur_after=1; fi
        else ur_after=$?; fi
    fi
    if ufs_reopen_work_cleanup; then ur_work_cleanup=0; else ur_work_cleanup=$?; fi
    ur_unchanged=false; ur_accepted=false
    if [ "$ur_before:$ur_after" = 0:0 ] && [ "$ur_before_sha" = "$ur_after_sha" ]; then ur_unchanged=true; fi
    if [ "$ur_preparation:$ur_before:$ur_transaction:$ur_cleanup:$ur_after:$ur_work_cleanup" = 0:0:0:0:0:0 ] &&
        [ "$ur_wrong_rejected:$ur_unlocked:$ur_fsck_ok:$ur_payload_match:$ur_closed" = 1:1:1:1:1 ]; then
        ur_accepted=true
    fi
    ufs_reopen_publish || return 1
    [ "$ur_accepted" = true ]
}
