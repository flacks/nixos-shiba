# Source-only helpers for the dedicated original GPT diagnostic PID 1.
# Sourcing this file runs no commands and never starts a receiver or writer.
gpt_debug_profile_allowed() {
    [ "$#" = 4 ] || return 1
    case "$1:$2:$3:$4" in
        core_gpt1:mainline-gpt-original-v1:1:7.3.0-rc7-shiba-gpt-original1) return 0 ;;
        *) return 1 ;;
    esac
}

gpt_original_directory_ok() (
    exec 3>&-
    [ "$#" = 0 ] || return 1
    gpt_home=/run/shiba-gpt-original
    [ -d "$gpt_home" ] && [ ! -L "$gpt_home" ] || return 1
    gpt_metadata=$(bb stat -c '%u:%a' "$gpt_home") || return 1
    [ "$gpt_metadata" = 0:700 ] || return 1
    gpt_directory_fs=$(bb stat -f -c %t "$gpt_home") || return 1
    [ "$gpt_directory_fs" = 1021994 ] || return 1
    bb awk -v path="$gpt_home" '
        $5 == path {
            matches++
            for (i=7; i<=NF; i++)
                if ($i=="-" && $(i+1)=="tmpfs" && $4=="/" &&
                    $6 ~ /(^|,)rw(,|$)/ && $6 ~ /(^|,)nodev(,|$)/ &&
                    $6 ~ /(^|,)nosuid(,|$)/ && $6 ~ /(^|,)noexec(,|$)/) valid++
        }
        END { exit !(matches==1 && valid==1) }
    ' /proc/self/mountinfo
)

gpt_original_prepare() (
    exec 3>&-
    [ "$#" = 0 ] && [ "${trial:-}" = mainline-gpt-original-v1 ] || return 1
    gpt_uid=$(bb id -u) || return 1
    [ "$gpt_uid" = 0 ] || return 1
    [ -d /run ] && [ ! -L /run ] || return 1
    gpt_parent_fs=$(bb stat -f -c %t /run) || return 1
    case "$gpt_parent_fs" in 1021994|858458f6) ;; *) return 1 ;; esac
    [ ! -e /run/shiba-gpt-original ] && [ ! -L /run/shiba-gpt-original ] || return 1
    bb mkdir -m 0700 /run/shiba-gpt-original &&
        bb mount -t tmpfs -o size=2m,mode=0700,nodev,nosuid,noexec tmpfs /run/shiba-gpt-original &&
        gpt_original_directory_ok || return 1
    gpt_entries=$(bb ls -A /run/shiba-gpt-original) || return 1
    [ -z "$gpt_entries" ]
)
