#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Stage 1 only. Run in a private directory with the checked diagnostic
# binary and the existing RAM transaction guards. No target arguments.
# shellcheck shell=busybox
set -eu
umask 077
ulimit -c 0
export LC_ALL=C
readonly rc_work=/run/shiba-km-ram rc_loop=/dev/loop0 rc_name=shiba-km-ram
readonly rc_mapper=/dev/mapper/shiba-km-ram rc_backing=/run/shiba-km-ram/backing.luks
readonly ufs=/sys/bus/platform/devices/13200000.ufs

bb() { busybox "$@"; }
locked() {
    test -f /run/mobile-luks-unlock/mobile-root.ready &&
        test ! -e /dev/mapper/mobile-root && test ! -L /dev/mapper/mobile-root
}
preflight() {
    test "$(id -u)" = 0
    grep -Fqw shiba_trial=usb-reconnect-2 /proc/cmdline
    grep -Fqw kvm-arm.mode=protected /proc/cmdline
    test -c /dev/trusty-ipc-dev0
    test "$(cat "$ufs/shiba_storage_ready")" = idle
    test "$(cat "$ufs/shiba_storage_first")" = idle
    test "$(ramcrypto_dev_number "$rc_loop")" = 7:0
    test "$(readlink -f /sys/dev/block/7:0)" = /sys/devices/virtual/block/loop0
    test ! -e /sys/block/loop0/loop/backing_file
    test ! -e /sys/class/block/dm-0
    test ! -e "$rc_work" && test ! -L "$rc_work" || return 1
    ramcrypto_path_mount_absent "$rc_work"
    ramcrypto_map_absent
    locked
    if test -e /proc/swaps; then awk 'END {exit NR != 1}' /proc/swaps; fi
}
cleanup() {
    result=$?
    trap - EXIT
    set +e
    exec 8>&-
    if test -n "$worker"; then wait "$worker" || result=1; fi
    if ! ramcrypto_map_absent; then
        test "$attached" = yes && ramcrypto_map_ok &&
            timeout 12 cryptsetup close "$rc_name" && ramcrypto_map_absent || exit 1
    fi
    if test "$attached" = yes; then
        ramcrypto_loop_ok && losetup -d "$rc_loop" &&
            test ! -e /sys/block/loop0/loop/backing_file || exit 1
    fi
    if test "$mounted" = yes; then
        ramcrypto_work_mount_ok && umount "$rc_work" || exit 1
    fi
    ramcrypto_path_mount_absent "$rc_work" && rmdir "$rc_work" && locked || exit 1
    echo "cleanup=passed"
    exit "$result"
}
mount_work() {
    mount -t tmpfs -o size=80m,mode=0700,nodev,nosuid,noexec tmpfs "$rc_work"
    mounted=yes
    ramcrypto_work_mount_ok
}
prepare_volume() {
    ramcrypto_work_mount_ok
    (set -C; : >"$rc_backing")
    truncate -s 67108864 "$rc_backing"
    ramcrypto_backing_ok "$rc_backing"
    # A disposable printable recovery phrase, independent of KeyMint.
    head -c 24 /dev/urandom | base64 | tr -d '\n' >"$rc_work/recovery"
    test "$(stat -c '%u:%a:%h:%s' "$rc_work/recovery")" = 0:600:1:32
    # Only format the ordinary file, before binding the test loop.
    ramcrypto_backing_ok "$rc_backing"
    timeout 20 cryptsetup luksFormat --batch-mode --type luks2 --key-slot 0 \
        --cipher aes-xts-plain64 --key-size 512 --pbkdf argon2id \
        --pbkdf-memory 32768 --pbkdf-parallel 1 --pbkdf-force-iterations 4 \
        --key-file "$rc_work/recovery" "$rc_backing"
    attach_volume
}
attach_volume() {
    ramcrypto_backing_ok "$rc_backing"
    test ! -e /sys/block/loop0/loop/backing_file
    losetup "$rc_loop" "$rc_backing"
    attached=yes
    ramcrypto_loop_ok
    echo "volume=ready"
}
start_storage() {
    (printf 'disposable-luks\n' >"$ufs/shiba_storage_first") &
    worker=$!
    ticks=0
    while test "$ticks" -lt 150; do
        case "$(cat "$ufs/shiba_storage_ready")" in
            ready) return 0 ;;
            idle|starting) ;;
            *) return 1 ;;
        esac
        sleep 0.1
        ticks=$((ticks + 1))
    done
    return 1
}
close_volume() {
    ramcrypto_map_ok
    timeout 12 cryptsetup close "$rc_name"
    ramcrypto_map_absent
}
exercise_volume() {
    locked
    ramcrypto_loop_ok
    ramcrypto_map_absent
    ./shiba-keymint-test --ram-enroll
    echo "enroll=passed"
    # Use the same source and mapper arguments as a Mobile LUKS provider.
    ramcrypto_loop_ok
    ramcrypto_map_absent
    ./shiba-keymint-test --ram-open "$rc_loop" "$rc_name"
    ramcrypto_map_ok
    echo "provider=passed"
    # Write a public marker only through the verified RAM mapping.
    printf 'Shiba disposable LUKS volume\n' >"$rc_work/marker"
    dd if="$rc_work/marker" of="$rc_mapper" bs=4096 conv=sync,fsync 2>/dev/null
    close_volume
    mv -f "$rc_work/altered" "$rc_work/envelope"
    ramcrypto_loop_ok
    if ./shiba-keymint-test --ram-open "$rc_loop" "$rc_name" 2>"$rc_work/provider.err"; then
        return 1
    fi
    # Only the expected KeyMint authentication error counts as this control.
    test "$(cat "$rc_work/provider.err")" = 'KeyMint op=0x33 status=-30 expected=0'
    ramcrypto_map_absent
    echo "altered=refused"
    ramcrypto_loop_ok
    timeout 12 cryptsetup open --type luks2 --key-slot 0 --key-file "$rc_work/recovery" \
        "$rc_loop" "$rc_name"
    ramcrypto_map_ok
    head -c "$(stat -c %s "$rc_work/marker")" "$rc_mapper" >"$rc_work/readback"
    cmp -s "$rc_work/marker" "$rc_work/readback"
    close_volume
    echo "fallback=passed"
}
main() {
    test "$#" = 0
    test "$(stat -c '%u:%a' .)" = 0:700
    grep -Fqw shiba.storage_follow=5 /proc/cmdline
    load_guards .
    preflight
    worker='' mounted=no attached=no
    mkdir -m 700 "$rc_work"
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
    mount_work
    prepare_volume
    start_storage
    # FD 8 keeps the one admitted channel across the three short-lived clients.
    exec 8<>/dev/trusty-ipc-dev0
    exercise_volume
    exec 8>&-
    wait "$worker"
    worker=
    test "$(cat "$ufs/shiba_storage_ready")" = closed
    locked
}
load_guards() {
    . "$1/crypto-ram-policy.sh"
    . "$1/crypto-ram-device.sh"
    # The shared map check uses the original RAM image's absolute tool path.
    rc_exec() {
        test "$1" = /bin/dmsetup || return 1
        shift
        timeout 5 dmsetup "$@"
    }
}
if test "$0" != /etc/boot/shiba-keymint-stage.sh; then main "$@"; fi
