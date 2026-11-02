# Sourced metadata policy; no operation runs merely by sourcing this file.
fscrypto_read_equals() (
    [ "$#" = 2 ] || return 1
    value=$(bb cat "$1") || return 1
    [ "$value" = "$2" ]
)

fscrypto_status_ok() (
    [ "$#" = 2 ] || return 1
    case "$2" in ''|0*|*[!0-9]*) return 1 ;; esac
    [ "${#2}" -le 6 ] && [ "$2" -le 131072 ] || return 1
    case "$1" in *'
'*) return 1 ;; esac
    IFS=' ' read -r start length target extra <<EOF
$1
EOF
    [ "$start" = 0 ] && [ "$length" = "$2" ] &&
        [ "$target" = crypt ] && [ -z "$extra" ]
)

fscrypto_mount_metadata_ok() {
    [ "$#" = 3 ] && [ -r "$1" ] || return 1
    bb awk -v target="$2" -v device="$3" '
        $5 == target {
            matches++
            separator = 0; separators = 0
            for (i = 7; i <= NF; i++) if ($i == "-") {
                separator = i; separators++
            }
            if ($3 == device && $4 == "/" && $6 ~ /(^|,)rw(,|$)/ &&
                separators == 1 && NF >= separator + 3 &&
                $(separator + 1) == "ext4") valid++
        }
        END { exit !(matches == 1 && valid == 1) }
    ' "$1"
}

fscrypto_map_metadata_ok() (
    [ "$#" = 3 ] || return 1
    fscrypto_read_equals "$1/ro" 0 && fscrypto_read_equals "$1/dm/name" "$2" || return 1
    uuid=$(bb cat "$1/dm/uuid") || return 1
    case "$uuid" in CRYPT-LUKS2-*-"$2") ;; *) return 1 ;; esac
    count=0
    for slave in "$1/slaves/"*; do
        [ -L "$slave" ] && [ "${slave##*/}" = sda13 ] || return 1
        resolved=$(bb readlink -f "$slave") || return 1
        [ "$resolved" = "$3" ] || return 1
        count=$((count+1))
    done
    [ "$count" = 1 ]
)

fscrypto_target_metadata_ok() (
    [ "$#" = 2 ] || return 1
    part=$(bb readlink -f "$1") && disk=$(bb readlink -f "$2") || return 1
    [ "${disk##*/}" = sda ] && [ "$part" = "$disk/sda13" ] || return 1
    fscrypto_read_equals "$part/ro" 0 && fscrypto_read_equals "$disk/ro" 0 &&
        fscrypto_read_equals "$part/partition" 13 &&
        fscrypto_read_equals "$part/start" 1227824 &&
        fscrypto_read_equals "$part/size" 131072 &&
        fscrypto_read_equals "$part/dev" 8:13 &&
        fscrypto_read_equals "$disk/dev" 8:0 &&
        fscrypto_read_equals "$disk/size" 499490816 &&
        fscrypto_read_equals "$disk/queue/logical_block_size" 4096 &&
        fscrypto_read_equals "$disk/queue/physical_block_size" 4096 || return 1
    uevent=$(bb cat "$part/uevent") || return 1
    labels=0
    while IFS='=' read -r key value; do
        if [ "$key" = PARTNAME ]; then
            [ "$value" = boot_a ] || return 1
            labels=$((labels+1))
        fi
    done <<EOF
$uevent
EOF
    [ "$labels" = 1 ]
)

fscrypto_parent_is_pid1() {
    # The shell must open /proc/self. An external reader observes its own PID.
    fc_parent_count=0
    while read -r fc_parent_field fc_parent_value fc_parent_extra; do
        if [ "$fc_parent_field" = PPid: ]; then
            [ "$fc_parent_value" = 1 ] && [ -z "$fc_parent_extra" ] || return 1
            fc_parent_count=$((fc_parent_count+1))
        fi
    done </proc/self/status
    [ "$fc_parent_count" = 1 ]
}


fscrypto_image_file_ok() {
    [ "$#" = 1 ] && [ -f "$1" ] && [ ! -L "$1" ] || return 1
    fc_image_fs=$(bb stat -f -c %t "$1") || return 1
    [ "$fc_image_fs" = 1021994 ] || return 1
    fc_image_owner=$(bb id -u) || return 1
    fc_image_meta=$(bb stat -c '%u:%a:%h:%s' "$1") || return 1
    [ "$fc_image_meta" = "$fc_image_owner:600:1:67108864" ]
}
