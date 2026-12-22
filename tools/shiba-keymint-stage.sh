#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Only the diagnostic initrd includes this provider. The workstation moves
# an encrypted loop image and envelope between two independent USB boots.
# shellcheck shell=busybox
set -eu
test "$0" = /etc/boot/shiba-keymint-stage.sh
. /etc/boot/shiba-keymint-ram.sh
load_guards /etc/boot
readonly control=/run/shiba-km-stage
readonly ready=/run/mobile-luks-unlock/shiba-km-ram.ready
readonly client=/bin/shiba-keymint-test

# The physical layout task cannot run until finish returns successfully.
locked() {
    test ! -e /run/mobile-luks-unlock/mobile-root.ready &&
        test ! -e /dev/mapper/mobile-root && test ! -L /dev/mapper/mobile-root &&
        test "$(cat /sys/class/block/sda/ro)" = 1 &&
        test "$(cat /sys/class/block/sda35/ro)" = 1 &&
        awk '{s += $5} END {exit !(NR && s == 0)}' /sys/class/block/sd*/stat
}
wait_control() {
    ticks=0
    while test ! -f "$control/$1"; do
        test "$ticks" -lt 3000
        sleep 0.1
        ticks=$((ticks + 1))
    done
    locked
}
prepare_stage() {
    preflight
    mkdir -m 700 "$control" "$rc_work"
    mount_work
    : >"$control/ready"
    wait_control mode
    ramcrypto_work_mount_ok
    case "$(cat "$control/mode")" in
        create) prepare_volume ;;
        restore)
            test ! -e "$rc_work/recovery"
            test -f "$rc_work/envelope"
            attach_volume
            ;;
        *) return 1 ;;
    esac
    locked
    ramcrypto_map_absent
    : >"$control/attached"
}
open_stage() {
    test "$#" = 2
    test "$1" = "$rc_loop"
    test "$2" = "$rc_name"
    test -f "$control/attached"
    test ! -e "$ready"
    ramcrypto_loop_ok
    ramcrypto_map_absent
    mode=$(cat "$control/mode")
    start_storage
    exec 8<>/dev/trusty-ipc-dev0
    case "$mode" in
        create)
            "$client" --ram-enroll
            mv "$rc_work/envelope" "$rc_work/intact"
            mv "$rc_work/altered" "$rc_work/envelope"
            if "$client" --ram-open "$1" "$2" 2>"$rc_work/provider.err"; then
                return 1
            fi
            test "$(cat "$rc_work/provider.err")" = 'KeyMint op=0x33 status=-30 expected=0'
            ramcrypto_map_absent
            mv -f "$rc_work/intact" "$rc_work/envelope"
            ;;
        restore)
            test ! -e "$rc_work/recovery"
            "$client" --ram-reopen "$1" "$2"
            ramcrypto_map_ok
            ;;
        *) return 1 ;;
    esac
    exec 8>&-
    wait "$worker"
    test "$(cat "$ufs/shiba_storage_ready")" = closed
    locked
    if test "$mode" = create; then
        : >"$control/refused"
        # Require Mobile's own recovery path, including its readiness lock.
        return 1
    fi
    : >"$control/opened"
}
recover_stage() {
    test -f "$control/refused"
    test -f "$ready"
    test "$(cat "$control/mode")" = create
    ramcrypto_loop_ok
    ramcrypto_map_absent
    test "$(stat -c '%u:%a:%h:%s' "$rc_work/recovery")" = 0:600:1:32
    timeout 15 /bin/mobile-luks-open-locked "$rc_name" cryptsetup luksOpen \
        "$rc_loop" "$rc_name" --key-file=- <"$rc_work/recovery"
    : >"$control/recovered"
}
finish_stage() {
    test ! -e "$ready"
    ramcrypto_map_ok
    printf 'Shiba disposable LUKS volume\n' >"$rc_work/marker"
    mode=$(cat "$control/mode")
    case "$mode" in
        create)
            test -f "$control/refused"
            wait_control recovered
            rm "$rc_work/recovery"
            ramcrypto_map_ok
            dd if="$rc_work/marker" of="$rc_mapper" bs=4096 conv=sync,fsync 2>/dev/null
            ;;
        restore)
            test -f "$control/opened"
            test ! -e "$rc_work/recovery"
            head -c "$(stat -c %s "$rc_work/marker")" "$rc_mapper" >"$rc_work/readback"
            cmp -s "$rc_work/marker" "$rc_work/readback"
            ;;
        *) return 1 ;;
    esac
    close_volume
    ramcrypto_loop_ok
    losetup -d "$rc_loop"
    test ! -e /sys/block/loop0/loop/backing_file
    if test "$mode" = create; then
        : >"$control/export"
        wait_control exported
    fi
    ramcrypto_work_mount_ok
    umount "$rc_work"
    ramcrypto_path_mount_absent "$rc_work"
    rmdir "$rc_work"
    locked
    : >"$control/done"
}
grep -Fqw shiba.storage_follow=6 /proc/cmdline
locked
case "$1" in
    prepare) test "$#" = 1; prepare_stage ;;
    open) shift; open_stage "$@" ;;
    recover) test "$#" = 1; recover_stage ;;
    finish) test "$#" = 1; finish_stage ;;
    *) exit 1 ;;
esac
