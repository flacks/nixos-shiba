#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Development USB image only. Mobile invokes "open". Only a separate,
# interactive SSH session may enroll a volume while recovery is pending.
set -eu
umask 077
ulimit -c 0
export LC_ALL=C
readonly part=/dev/sda35 source=/dev/disk/by-partlabel/nixos-root
readonly work=/run/shiba-keymint-root ready=/run/mobile-luks-unlock/mobile-root.ready
readonly ufs=/sys/bus/platform/devices/13200000.ufs
readonly client=/bin/shiba-keymint-root

layout() {
    cryptsetup luksDump --dump-json-metadata "$part" >"$work/header"
    jq -es --arg mode "$1" '
        length == 1 and (.[0] |
        (if $mode == "enroll" then ["0"] else ["0","1"] end) as $slots |
        (.keyslots | keys == $slots) and
        (all(.keyslots[]; .type == "luks2" and .kdf.type == "argon2id" and
             ((has("priority") | not) or .priority == 1))) and
        (.tokens | keys == (if $mode == "open" then ["0"] else [] end)) and
        (.segments | keys == ["0"]) and .segments["0"].type == "crypt" and
        (.segments["0"] | (has("flags") | not) or .flags == []) and
        (.digests | keys == ["0"]) and .digests["0"].keyslots == $slots and
        .digests["0"].segments == ["0"] and
        (.config | type == "object") and
        (.config | (has("requirements") | not) or .requirements == {}) and
        (.config | (has("flags") | not) or .flags == []))
    ' "$work/header" >/dev/null
}

read_token() {
    cryptsetup token export --token-id 0 "$part" >"$work/token"
    jq -ers --arg uuid "$uuid" '
        select(length == 1) | .[0] |
        select(keys == ["envelope","keyslots","type","uuid"] and
               .type == "shiba-keymint-dev" and .keyslots == ["1"] and .uuid == $uuid) |
        .envelope | select(type == "string" and length <= 1456 and
            test("^[A-Za-z0-9+/]+={0,2}$"))
    ' "$work/token" >"$work/encoded"
    base64 -d <"$work/encoded" >"$work/readback"
    base64 <"$work/readback" | tr -d '\n' >"$work/canonical"
    test "$(cat "$work/canonical")" = "$(cat "$work/encoded")"
}

install_token() {
    layout added
    base64 <"$work/envelope" | tr -d '\n' >"$work/encoded"
    jq -Rsc --arg uuid "$uuid" '
        select(length > 0 and length <= 1456) |
        {type:"shiba-keymint-dev", keyslots:["1"], uuid:$uuid, envelope:.}
    ' "$work/encoded" >"$work/token"
    cryptsetup token import --token-id 0 --json-file "$work/token" "$part"
    layout open
    read_token
    cmp -s "$work/readback" "$work/envelope"
}

start_storage() {
    (printf 'development-luks\n' >"$ufs/shiba_storage_first") &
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

cleanup() {
    if test -n "$worker"; then wait "$worker" || :; fi
    rm -f "$work/header" "$work/envelope" "$work/token" "$work/encoded" \
        "$work/readback" "$work/canonical"
    rmdir "$work"
}

main() {
    case "$1" in
        open)
            test "$#" = 3 && test "$2" = "$source" && test "$3" = mobile-root || exit 2
            test ! -e "$ready"
            ;;
        enroll)
            test "$#" = 1 && test -t 0 && test -t 1 || exit 2
            test -f "$ready" && test ! -L "$ready" || exit 1
            exec 9<"$ready"
            flock -n 9
            test "$(cat "$ready")" = ready
            ;;
        *) exit 2 ;;
    esac
    test "$(id -u)" = 0
    test "$(tr ' ' '\n' </proc/cmdline | grep '^shiba.storage_follow=')" = shiba.storage_follow=7
    grep -Fqw kvm-arm.mode=protected /proc/cmdline
    test -f /run/shiba-physical-root/ready.json
    test "$(cat /sys/class/block/sda/device/scsi_disk/*/shiba_root_write)" = 1
    test -b "$part"
    test "$(readlink -f "$source")" = "$part"
    test "$(cat /sys/class/block/sda35/start)" = 86708224
    test "$(cat /sys/class/block/sda35/size)" = 412782552
    test ! -e /dev/mapper/mobile-root
    test ! -L /dev/mapper/mobile-root
    test -c /dev/trusty-ipc-dev0
    test "$(cat "$ufs/shiba_storage_ready")" = idle
    test "$(cat "$ufs/shiba_storage_first")" = idle
    worker=
    mkdir -m 700 "$work"
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
    uuid=$(cryptsetup luksUUID "$part")
    test -n "$uuid"
    layout "$1"
    if test "$1" = enroll; then
        start_storage
        "$client" --enroll
        install_token
        echo "KeyMint slot 1 and token 0 verified. Use your recovery passphrase to finish this boot."
    else
        read_token
        mv "$work/readback" "$work/envelope"
        start_storage
        "$client" --open
        test -b /dev/mapper/mobile-root
    fi
}

main "$@"

