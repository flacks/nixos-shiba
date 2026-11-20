# The generated initrd command supplies immutable layout and seed parameters.
fail() {
    printf 'shiba-root-install: %s\n' "$*" >&2
    exit 1
}

seed_matches() {
    seed_hash_line=$(sha256sum < "$1") || return 1
    [ "${seed_hash_line%% *}" = "$seed_sha256" ]
}

receive_seed() (
    umask 077
    mkdir "$state" || fail 'This boot already admitted a seed upload'
    partial="$state/seed.partial"
    trap 'rm -f "$partial"' EXIT
    trap 'exit 1' HUP INT TERM
    timeout 600 head -c "$((seed_bytes + 1))" > "$partial" ||
        fail 'Seed upload failed'
    [ "$(stat -c %s "$partial")" = "$seed_bytes" ] &&
        seed_matches "$partial" || fail 'Seed length or digest differs'
    chmod 0400 "$partial" && mv "$partial" "$state/seed" ||
        fail 'Could not publish the verified seed'
    printf 'SHIBA_ROOT_SEED_READY\n'
)

open_verified_seed() {
    owner=$(id -u)
    [ -d "$state" ] && [ ! -L "$state" ] &&
        [ "$(stat -c %u:%a "$state")" = "$owner:700" ] ||
        fail 'Invalid seed staging directory'
    seed="$state/seed"
    [ -f "$seed" ] && [ ! -L "$seed" ] &&
        [ "$(stat -c %u:%a:%h:%s "$seed")" = "$owner:400:1:$seed_bytes" ] ||
        fail 'Invalid staged seed'
    seed_identity=$(stat -c %d:%i:%u:%a:%h:%s "$seed") ||
        fail 'Could not identify the staged seed'
    exec 3< "$seed"
    [ "$(stat -Lc %d:%i:%u:%a:%h:%s /proc/self/fd/3)" = "$seed_identity" ] &&
        seed_matches /proc/self/fd/3 || fail 'Staged seed identity or digest differs'
}

device_number() {
    node_hex=$(stat -c %t:%T "$1") || return 1
    printf '%u:%u\n' "0x${node_hex%:*}" "0x${node_hex#*:}"
}

unmounted() {
    awk -v number="$1" '$3 == number { exit 1 }' /proc/self/mountinfo
}

target_idle() {
    set -- "$partition"/holders/*
    [ -d "$partition/holders" ] && [ ! -e "$1" ] &&
        [ ! -e "/dev/mapper/$map_name" ] && [ ! -L "/dev/mapper/$map_name" ] &&
        unmounted "$target_number"
}

bind_mapping() {
    set -- "$partition"/holders/*
    [ "$#" -eq 1 ] && [ -d "$1/dm" ] &&
        [ "$(cat "$1/dm/name")" = "$map_name" ] || return 1
    dm="$1"
    dm_uuid=$(cat "$dm/dm/uuid") || return 1
    case "$dm_uuid" in
        CRYPT-LUKS2-*-"$map_name") ;;
        *) return 1 ;;
    esac
    uuid=${dm_uuid#CRYPT-LUKS2-}
    uuid=${uuid%"-$map_name"}
    case "$uuid" in *[!0-9a-f]*) return 1 ;; esac
    [ "${#uuid}" -eq 32 ] || return 1
    set -- "$dm"/slaves/*
    [ "$#" -eq 1 ] && [ "$1" -ef "$partition" ] || return 1
    mapper="/dev/${dm##*/}"
    mapper_number=$(cat "$dm/dev") || return 1
    [ -b "$mapper" ] && [ ! -L "$mapper" ] &&
        [ "$(device_number "$mapper")" = "$mapper_number" ] && unmounted "$mapper_number"
}

retire_mapping() {
    install_status=$1
    trap - EXIT HUP INT TERM
    if [ "$opening" = yes ] && ! target_idle; then
        if ! bind_mapping || ! cryptsetup close "$map_name"; then
            printf 'shiba-root-install: Mapping retirement requires inspection\n' >&2
            install_status=1
        fi
    fi
    exit "$install_status"
}

filesystem_bytes() (
    set -o pipefail
    dumpe2fs -h "$mapper" 2>/dev/null |
        awk '/^Block count:/ { blocks = $3 } /^Block size:/ { size = $3 }
             END { if (size != 4096 || blocks !~ /^[0-9]+$/) exit 1
                   printf "%.0f\n", blocks * size }'
)

check_storage_signatures() {
    # Ignore the parent GPT entry when probing signatures on the partition.
    if "$probe_command" -p -D -o export "$target" >/dev/null; then
        fail 'The root partition already has a recognized storage signature'
    else
        [ "$?" -eq 2 ] || fail 'Could not exclude an existing storage signature'
    fi
    # Safe probing may miss a secondary LUKS2 header after an interrupted write.
    for offset in 0 16384 32768 65536 131072 262144 524288 1048576 2097152 4194304; do
        magic=$(set -o pipefail; od -An -tx1 -N6 -j "$offset" "$target" | tr -d '[:space:]') ||
            fail 'Could not read the LUKS header locations'
        [ "${#magic}" -eq 12 ] || fail 'Short read at a LUKS header location'
        case "$magic" in
            4c554b53babe|534b554cbabe) fail 'The root partition already has a LUKS header marker' ;;
        esac
    done
}

install_root() {
    [ -t 0 ] && [ -t 1 ] && [ -t 2 ] || fail 'Installation requires an interactive terminal'
    umask 077
    open_verified_seed
    mkdir "$state/attempt" || fail 'This boot already admitted an installation attempt'

    partition="/sys/class/block/${target##*/}"
    target_number=$(device_number "$target") || fail 'Cannot identify the root partition'
    [ -b "$target" ] && [ ! -L "$target" ] &&
        [ "$(cat "$partition/dev")" = "$target_number" ] &&
        [ "$(cat "$partition/ro")" = 0 ] &&
        [ "$(blockdev --getsize64 "$target")" = "$root_bytes" ] &&
        [ "$(blockdev --getss "$target")" = 4096 ] &&
        target_idle || fail 'Root partition identity, geometry or idle state differs'

    check_storage_signatures

    # 32,768 512-byte sectors reserve 16 MiB for the two LUKS2 headers and keyslots.
    usable_bytes=$((root_bytes - 16777216))
    [ "$seed_bytes" -lt "$usable_bytes" ] || fail 'The seed does not fit the encrypted extent'
    cryptsetup luksFormat --type luks2 --batch-mode --verify-passphrase \
        --cipher aes-xts-plain64 --key-size 512 --sector-size 4096 --offset 32768 \
        --pbkdf argon2id --pbkdf-memory 262144 --pbkdf-parallel 2 --iter-time 2000 \
        --timeout 180 "$target" || fail 'LUKS2 format failed'
    target_idle || fail 'Root partition acquired a holder after format'

    opening=yes
    trap 'retire_mapping "$?"' EXIT
    trap 'exit 1' HUP INT TERM
    cryptsetup open --type luks2 --timeout 180 "$target" "$map_name" ||
        fail 'Could not open the new LUKS2 container'
    bind_mapping && [ "/dev/mapper/$map_name" -ef "$mapper" ] &&
        [ "$(blockdev --getsize64 "$mapper")" = "$usable_bytes" ] &&
        [ "$(blockdev --getss "$mapper")" = 4096 ] ||
        fail 'Opened mapping does not match the reviewed root extent'

    dd if=/proc/self/fd/3 of="$mapper" bs=1048576 oflag=direct conv=notrunc,fsync ||
        fail 'Could not write and sync the ext4 seed'
    readback=$(set -o pipefail
        dd if="$mapper" bs=1048576 iflag=direct,count_bytes count="$seed_bytes" status=none | sha256sum
    ) ||
        fail 'Could not read the installed seed back'
    [ "${readback%% *}" = "$seed_sha256" ] || fail 'Installed seed digest differs'
    e2fsck -f -n "$mapper" && [ "$(filesystem_bytes)" = "$seed_bytes" ] ||
        fail 'Installed seed is not a clean ext4 filesystem of the expected size'

    resize2fs "$mapper" && sync "$mapper" &&
        blockdev --flushbufs "$mapper" && e2fsck -f -n "$mapper" &&
        [ "$(filesystem_bytes)" = "$usable_bytes" ] ||
        fail 'Offline ext4 expansion or verification failed'
    bind_mapping && cryptsetup close "$map_name" || fail 'Could not retire the installer mapping'
    opening=no
    target_idle && sync "$target" || fail 'Root partition did not finish idle and synced'
    exec 3<&-
    rm -f "$seed"
    printf 'SHIBA_ROOT_INSTALLED ext4_bytes=%s\n' "$usable_bytes"
}

check_shiba_root() {
    [ "$(id -u)" = 0 ] && [ "$(uname -r)" = 7.3.0-rc7-shiba-mobile-root1 ] &&
        awk '$2 == "/run" && $3 == "tmpfs" { found = 1 } END { exit !found }' /proc/mounts ||
        fail 'Installer requires the bound Shiba Mobile initrd and RAM staging'
    ready=/run/shiba-physical-root/ready.json
    expected=$(printf '{"protocol":1,"layoutDigest":"%s","source":"/dev/disk/by-partlabel/nixos-root"}' "$layout_digest")
    [ -f "$ready" ] && [ ! -L "$ready" ] &&
        [ "$(stat -c %u:%a:%h "$ready")" = 0:400:1 ] &&
        [ "$(stat -c %d "$ready")" = "$(stat -c %d /run)" ] &&
        [ "$(cat "$ready")" = "$expected" ] ||
        fail 'PID 1 has not verified the reviewed GPT and activated its root grant'
    set -- /sys/class/block/sda/device/scsi_disk/*/shiba_root_write
    [ "$#" -eq 1 ] && [ -f "$1" ] && [ "$(cat "$1")" = 1 ] &&
        [ "$(readlink -f /dev/disk/by-partlabel/nixos-root)" = "$target" ] &&
        [ "$(cat /sys/class/block/sda35/start)" = 86708224 ] &&
        [ "$(cat /sys/class/block/sda35/size)" = 412782552 ] &&
        [ "$(cat /sys/class/block/sda/ro)" = 0 ] ||
        fail 'Shiba root grant or partition geometry differs'
}

physical_root_install() {
    [ "$#" -eq 1 ] || fail 'Use receive or install'
    case "$1" in
        receive) check_shiba_root; receive_seed ;;
        install) check_shiba_root; install_root ;;
        *) fail 'Use receive or install' ;;
    esac
}
