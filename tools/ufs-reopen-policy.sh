# Sourced read-only metadata policy; definitions perform no operations.
ufs_reopen_read_equals() (
    [ "$#" = 2 ] || return 1
    value=$(bb cat "$1") || return 1
    [ "$value" = "$2" ]
)

ufs_reopen_target_metadata_ok() (
    [ "$#" = 2 ] || return 1
    part=$(bb readlink -f "$1") && disk=$(bb readlink -f "$2") || return 1
    [ "${disk##*/}" = sda ] && [ "$part" = "$disk/sda13" ] || return 1
    ufs_reopen_read_equals "$part/ro" 1 && ufs_reopen_read_equals "$disk/ro" 1 &&
        ufs_reopen_read_equals "$part/partition" 13 &&
        ufs_reopen_read_equals "$part/start" 1227824 &&
        ufs_reopen_read_equals "$part/size" 131072 &&
        ufs_reopen_read_equals "$part/dev" 8:13 &&
        ufs_reopen_read_equals "$disk/dev" 8:0 &&
        ufs_reopen_read_equals "$disk/size" 499490816 &&
        ufs_reopen_read_equals "$disk/queue/logical_block_size" 4096 &&
        ufs_reopen_read_equals "$disk/queue/physical_block_size" 4096 || return 1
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

ufs_reopen_map_metadata_ok() (
    [ "$#" = 3 ] || return 1
    ufs_reopen_read_equals "$1/ro" 1 && ufs_reopen_read_equals "$1/dm/name" "$2" || return 1
    uuid=$(bb cat "$1/dm/uuid") || return 1
    case "$uuid" in ''|*[!A-Za-z0-9-]*) return 1 ;; esac
    [ "${#uuid}" -le 128 ] || return 1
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

ufs_reopen_status_ok() (
    [ "$#" = 2 ] || return 1
    case "$2" in ''|0*|*[!0-9]*) return 1 ;; esac
    [ "${#2}" -le 6 ] && [ "$2" -le 131072 ] || return 1
    case "$1" in *'
'*) return 1 ;; esac
    IFS=' ' read -r start length target extra <<EOF
$1
EOF
    [ "$start" = 0 ] && [ "$length" = "$2" ] && [ "$target" = crypt ] && [ -z "$extra" ]
)

ufs_reopen_mount_metadata_ok() {
    [ "$#" = 3 ] && [ -r "$1" ] || return 1
    bb awk -v target="$2" -v device="$3" '
        function option(text, wanted, fields, n, i, count) {
            n=split(text, fields, ","); count=0
            for (i=1; i<=n; i++) if (fields[i]==wanted) count++
            return count
        }
        $5==target {
            matches++; separator=0; separators=0
            for (i=7; i<=NF; i++) if ($i=="-") { separator=i; separators++ }
            if ($3==device && $4=="/" && separators==1 && NF==separator+3 &&
                option($6,"ro")==1 && option($6,"rw")==0 &&
                option($6,"nodev")==1 && option($6,"nosuid")==1 && option($6,"noexec")==1 &&
                $(separator+1)=="ext4" && option($(separator+3),"ro")==1 &&
                option($(separator+3),"rw")==0) valid++
        }
        END { exit !(matches==1 && valid==1) }
    ' "$1"
}
