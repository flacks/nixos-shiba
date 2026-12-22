#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Installed Shiba only. The host reads this summary over pinned USB SSH.
set -euo pipefail
ulimit -c 0
export LC_ALL=C

# Keep metadata on the handset, including salts, digests and token contents.
# Only recognize the existing recovery layout. Never select a new keyslot.
summarize_luks() {
    "$1" -ers '
        if length != 1 then error("expected one header") else .[0] end
        | if (.keyslots | keys == ["0"]) and
             .keyslots["0"].type == "luks2" and
             .keyslots["0"].kdf.type == "argon2id" and
             (.keyslots["0"] | (has("priority") | not) or .priority == 1) and
             .tokens == {} and
             (.segments | keys == ["0"]) and .segments["0"].type == "crypt" and
             (.segments["0"] | (has("flags") | not) or .flags == []) and
             (.digests | keys == ["0"]) and .digests["0"].keyslots == ["0"] and
             .digests["0"].segments == ["0"] and
             (.config | type == "object") and
             (.config | (has("requirements") | not) or .requirements == {}) and
             (.config | (has("flags") | not) or .flags == [])
          then "single-bound-argon2id"
          else "review-required"
          end
    ' 2>/dev/null
}

check_root() {
    test "$(id -u)" = 0
    test "$(cat /proc/1/comm)" = systemd
    test "$(findmnt -rn -o SOURCE,FSTYPE /)" = "/dev/mapper/mobile-root ext4"
    test -b /dev/mapper/mobile-root
    test -b /dev/sda35
    test "$(readlink -f /dev/disk/by-partlabel/nixos-root)" = /dev/sda35
    test "$(cat /sys/class/block/sda35/start)" = 86708224
    test "$(cat /sys/class/block/sda35/size)" = 412782552
    local dm
    dm=/sys/class/block/$(basename "$(readlink -f /dev/mapper/mobile-root)")
    test "$(cat "$dm/dm/name")" = mobile-root
    grep -q '^CRYPT-LUKS2-' "$dm/dm/uuid"
    set -- "$dm"/slaves/*
    test "$#" = 1
    test "$1" = "$dm/slaves/sda35"
    test -e "$1"
}

check_root
grep -Fqw shiba.storage_follow=6 /proc/cmdline
test -f /run/boot/ssh-host-key
test ! -e /dev/mapper/shiba-km-ram
test ! -e /sys/block/loop0/loop/backing_file
test ! -e /run/shiba-km-ram
# jq is a runtime dependency in this generation but isn't on its PATH.
jq_path=$(nix-store -q --requisites /run/current-system |
    grep -E '^/nix/store/[a-z0-9]{32}-jq-[0-9.]+-bin$')
[[ $jq_path =~ ^/nix/store/[a-z0-9]{32}-jq-[0-9.]+-bin$ ]]
layout=$(timeout 10 cryptsetup luksDump --dump-json-metadata /dev/sda35 2>/dev/null |
    summarize_luks "$jq_path/bin/jq")
check_root
state=absent
for source in /proc/cmdline /proc/bootconfig; do
    if test -e "$source"; then
        test -r "$source"
        if grep -Eq '(^|[[:space:]])androidboot\.verifiedbootstate[[:space:]]*=' "$source"; then
            state=present
        else
            test "$?" = 1
        fi
    fi
done
printf 'layout=%s\nverifiedbootstate=%s\n' "$layout" "$state"
