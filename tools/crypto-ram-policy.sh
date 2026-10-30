# Sourced policy only. No operation runs merely by sourcing this file.
ramcrypto_parent_is_pid1() {
    # The shell must open /proc/self. An external reader observes its own PID.
    rc_parent_count=0
    while read -r rc_parent_field rc_parent_value rc_parent_extra; do
        if [ "$rc_parent_field" = PPid: ]; then
            [ "$rc_parent_value" = 1 ] && [ -z "$rc_parent_extra" ] || return 1
            rc_parent_count=$((rc_parent_count+1))
        fi
    done </proc/self/status
    [ "$rc_parent_count" = 1 ]
}

ramcrypto_backing_ok() {
    [ "$#" = 1 ] && [ -f "$1" ] && [ ! -L "$1" ] || return 1
    [ "$(bb stat -f -c %t "$1")" = 1021994 ] || return 1
    [ "$(bb stat -c '%u:%a:%h:%s' "$1")" = "$(bb id -u):600:1:67108864" ]
}

ramcrypto_loop_metadata_ok() {
    [ "$#" = 2 ] || return 1
    [ "$(bb cat "$2/ro")" = 0 ] &&
        [ "$(bb cat "$2/loop/backing_file")" = "$1" ] &&
        [ "$(bb cat "$2/loop/offset")" = 0 ] &&
        [ "$(bb cat "$2/loop/sizelimit")" = 0 ] &&
        [ "$(bb cat "$2/loop/autoclear")" = 0 ]
}

ramcrypto_status_ok() (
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

ramcrypto_mount_metadata_ok() {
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

ramcrypto_map_metadata_ok() (
    [ "$#" = 3 ] || return 1
    [ "$(bb cat "$1/ro")" = 0 ] &&
        [ "$(bb cat "$1/dm/name")" = "$2" ] || return 1
    case "$(bb cat "$1/dm/uuid")" in CRYPT-LUKS2-*-"$2") ;; *) return 1 ;; esac
    count=0
    for slave in "$1/slaves/"*; do
        [ -L "$slave" ] && [ "${slave##*/}" = loop0 ] &&
            [ "$(bb readlink -f "$slave")" = "$3" ] || return 1
        count=$((count+1))
    done
    [ "$count" = 1 ]
)
