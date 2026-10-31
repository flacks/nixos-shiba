# Sourced PID1 service. No commands run merely by sourcing this file.
ufs_debug_profile_allowed() {
    [ "$#" = 4 ] || return 1
    case "$1:$2:$3:$4" in
        core_ufs1:mainline-ufs-filesystem-v1:1:7.3.0-rc7-shiba-ufs-fs1|core_ufs1:mainline-ufs-image-restore-v1:1:7.3.0-rc7-shiba-ufs-restore1) return 0 ;;
        *) return 1 ;;
    esac
}

ufs_restore_prepare() (
    exec 3>&-
    [ "${trial:-}" = mainline-ufs-image-restore-v1 ] && [ "$(bb id -u)" = 0 ] || return 1
    case "$(bb stat -f -c %t /run)" in 1021994|858458f6) ;; *) return 1 ;; esac
    [ ! -e /run/ufs-image-restore ] && [ ! -L /run/ufs-image-restore ] || return 1
    bb mkdir /run/ufs-image-restore &&
        bb mount -t tmpfs -o size=128m,mode=0700,nodev,nosuid,noexec tmpfs /run/ufs-image-restore &&
        ufs_restore_directory_ok
)

ufs_restore_directory_ok() (
    exec 3>&-
    ufs_home=/run/ufs-image-restore
    [ -d "$ufs_home" ] && [ ! -L "$ufs_home" ] &&
        [ "$(bb stat -c '%u:%a' "$ufs_home")" = 0:700 ] &&
        [ "$(bb stat -f -c %t "$ufs_home")" = 1021994 ] || return 1
    bb awk -v path="$ufs_home" '
        $5 == path {
            matches++
            for (i=7; i<=NF; i++) if ($i=="-" && $(i+1)=="tmpfs" && $4=="/" && $6 ~ /(^|,)rw(,|$)/) valid++
        }
        END { exit !(matches==1 && valid==1) }
    ' /proc/self/mountinfo
)

ufs_restore_ready() (
    exec 3>&-
    ufs_restore_directory_ok || return 1
    ufs_home=/run/ufs-image-restore
    for ufs_pair in ready:28 boot-a.original:67108864; do
        ufs_file=$ufs_home/${ufs_pair%:*}
        [ -f "$ufs_file" ] && [ ! -L "$ufs_file" ] &&
            [ "$(bb stat -c '%u:%a:%h:%s' "$ufs_file")" = "0:400:1:${ufs_pair#*:}" ] &&
            [ "$(bb stat -f -c %t "$ufs_file")" = 1021994 ] || return 1
    done
    [ "$(bb cat "$ufs_home/ready")" = SHIBA_UFS_IMAGE_RECEIVED_V1 ]
)

ufs_runtime_spawn() {
    case "$trial" in
        mainline-ufs-filesystem-v1)
            /bin/sh /libexec/ufs-filesystem-worker.sh 3>&- >/run/ufs-filesystem-worker.log 2>&1 &
            ;;
        mainline-ufs-image-restore-v1)
            /bin/shiba-ufs-image-restore 3>&- >/run/ufs-image-restore-worker.log 2>&1 &
            ;;
        *) return 1 ;;
    esac
    ufs_worker_pid=$!
    emit "SHIBA_UFS_WORKER_STARTED trial=$trial pid=$ufs_worker_pid"
}

ufs_runtime_tick() {
    [ "${ufs_attempted:-0}" = 1 ] || return 1
    [ "$ufs_worker_started" = 0 ] || return 0
    [ "${watchdog_mode:-}" = core_ufs1 ] &&
        [ "${wdt_owned:-0}:${wdt_feeding:-0}" = 1:1 ] && watchdog_is_owner || return 1
    case "${trial:-}" in
        mainline-ufs-filesystem-v1) ;;
        mainline-ufs-image-restore-v1) ufs_restore_ready || return 0 ;;
        *) return 1 ;;
    esac
    # Consume admission before the fork, including a failed child exec. PID1
    # never restarts this producer or treats its state flag as retirement.
    ufs_worker_started=1
    ufs_runtime_spawn
}

ufs_runtime_init() {
    [ "${ufs_attempted:-0}" = 0 ] || return 1
    ufs_attempted=1
    ufs_worker_started=0
    ufs_worker_pid=
    ufs_runtime_tick
}
