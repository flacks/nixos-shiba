# Sourced by the RAM-only init. No command runs merely by sourcing this file.
start_host_probe() {
    (
        emit "SHIBA_DEBUG_HOST_PING trial=$trial phase=begin"
        bb timeout -s KILL 3 /bin/busybox ping -I "$netif" -c 1 -W 1 \
            172.16.88.1 >"${debug_run:-/run}/host-ping.log" 2>&1
        result=$?
        emit "SHIBA_DEBUG_HOST_PING trial=$trial phase=end exit=$result"
    ) &
    probe_pid=$!
    emit "SHIBA_DEBUG_PROBE_STARTED trial=$trial pid=$probe_pid"
}

snapshot_process() {
    role=$1
    pid=$2
    [ -n "$pid" ] || return 0
    state=gone
    wchan=unavailable
    if [ -r "/proc/$pid/status" ]; then
        while read -r field value; do
            case "$field" in State:) state=$value; break ;; esac
        done <"/proc/$pid/status"
        [ ! -r "/proc/$pid/wchan" ] || read -r wchan <"/proc/$pid/wchan"
    fi
    emit "SHIBA_DEBUG_PROCESS trial=$trial role=$role pid=$pid state=$state wchan=$wchan"
}
