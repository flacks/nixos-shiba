#!/bin/busybox sh
# Dedicated filesystem/restore family; qualified RAM-crypto init is unchanged.
set -u
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }
emit() { echo "<6>$*" >/dev/kmsg; }
. /lib/ram-debug-runtime.sh
. /lib/watchdog-runtime.sh
. /lib/ufs-debug-runtime.sh

# SETUP_BEGIN
setup_rndis() {
    configfs=$1
    udc=$2
    [ "$udc" = 11210000.usb ] || return 1
    gadget=$configfs/usb_gadget/shiba
    bb mkdir -p "$gadget/strings/0x409" "$gadget/configs/c.1/strings/0x409" \
        "$gadget/functions/rndis.usb0" || return 1
    echo 0x1d6b >"$gadget/idVendor" || return 1
    echo 0x0104 >"$gadget/idProduct" || return 1
    echo 0x0100 >"$gadget/bcdDevice" || return 1
    echo 0x0200 >"$gadget/bcdUSB" || return 1
    echo 0xef >"$gadget/bDeviceClass" || return 1
    echo 2 >"$gadget/bDeviceSubClass" || return 1
    echo 1 >"$gadget/bDeviceProtocol" || return 1
    echo "${usb_serial:-shiba-debug68}" >"$gadget/strings/0x409/serialnumber" || return 1
    echo 'Mobile NixOS' >"$gadget/strings/0x409/manufacturer" || return 1
    echo 'Shiba RAM SSH diagnostic' >"$gadget/strings/0x409/product" || return 1
    echo RNDIS >"$gadget/configs/c.1/strings/0x409/configuration" || return 1
    echo 100 >"$gadget/configs/c.1/MaxPower" || return 1
    echo 02:68:00:00:00:01 >"$gadget/functions/rndis.usb0/host_addr" || return 1
    echo 02:68:00:00:00:02 >"$gadget/functions/rndis.usb0/dev_addr" || return 1
    bb ln -s "$gadget/functions/rndis.usb0" "$gadget/configs/c.1/rndis.usb0" || return 1
    # Binding is last; preceding failures leave this gadget disconnected.
    echo "$udc" >"$gadget/UDC" || return 1
}
# SETUP_END

ufs_debug_main() {
    [ "$#" = 0 ] && [ "$(bb id -u)" = 0 ] || return 1
    bb mount -t devtmpfs devtmpfs /dev || return 1
    bb mount -t proc proc /proc || return 1
    bb mount -t sysfs sysfs /sys || return 1
    IFS=' ' read -r init_pid init_stat </proc/self/stat || return 1
    trial=${SHIBA_DEBUG_TRIAL:-invalid}
    watchdog_mode=${SHIBA_DEBUG_WATCHDOG:-}
    ufs_debug_profile_allowed "$watchdog_mode" "$trial" "$init_pid" "$(bb uname -r)" || return 1
    export SHIBA_DEBUG_TRIAL=$trial
    case "$trial" in
        mainline-ufs-filesystem-v1) usb_serial=shiba-ufs-fs1 ;;
        mainline-ufs-image-restore-v1) usb_serial=shiba-ufs-restore1 ;;
        *) return 1 ;;
    esac
    bb mkdir -p /dev/pts /run/ssh /run/usb-proof /tmp || return 1
    case "$(bb stat -f -c %t /run)" in 1021994|858458f6) ;; *) return 1 ;; esac
    bb chmod 1777 /tmp || return 1
    bb mount -t devpts -o mode=620,ptmxmode=666 devpts /dev/pts || return 1
    bb ip link set lo up || return 1
    [ -s /etc/shiba/authorized_keys ] || return 1
    if [ "$trial" = mainline-ufs-image-restore-v1 ]; then
        ufs_restore_prepare || return 1
    fi
    netif=; ssh_pid=; probe_pid=
    emit "SHIBA_MAINLINE_VARIANT variant=$trial"
    emit "SHIBA_MAINLINE_INIT_REACHED trial=$trial release=$(bb uname -r)"
    printf 'SHIBA_RNDIS_PROOF trial=%s release=%s\n' "$trial" "$(bb uname -r)" >/run/usb-proof/proof.txt || return 1
    bb mount -t configfs configfs /sys/kernel/config || return 1
    attempt=0
    while [ ! -e /sys/class/udc/11210000.usb ] && [ "$attempt" -lt 15 ]; do
        bb sleep 1
        attempt=$((attempt+1))
    done
    [ -e /sys/class/udc/11210000.usb ] && setup_rndis /sys/kernel/config 11210000.usb || return 1
    emit "SHIBA_RNDIS_BOUND trial=$trial udc=11210000.usb"
    netif=$(bb cat /sys/kernel/config/usb_gadget/shiba/functions/rndis.usb0/ifname) || return 1
    case "$netif" in usb[0-9]*) ;; *) return 1 ;; esac
    bb ip link set "$netif" up && bb ip addr add 172.16.88.2/30 dev "$netif" || return 1
    emit "SHIBA_RNDIS_ADDRESS trial=$trial netif=$netif target=172.16.88.2/30 host=172.16.88.1"
    bb httpd -f -p 8080 -h /run/usb-proof &
    /bin/sh /libexec/ram-debug-sshd.sh >/run/ssh/server.log 2>&1 &
    ssh_pid=$!
    emit "SHIBA_DEBUG_SSH_STARTED trial=$trial pid=$ssh_pid"
    read -r uptime idle </proc/uptime || return 1
    watchdog_begin /sys/class/watchdog/watchdog0 /dev/watchdog0 /run/watchdog "$uptime" || return 1
    ufs_runtime_init || emit "SHIBA_UFS_WORKER_REFUSED trial=$trial gate=watchdog-owner"
    if [ "$trial" = mainline-ufs-image-restore-v1 ]; then
        emit "SHIBA_UFS_RECEIVER_AVAILABLE trial=$trial command=/bin/shiba-ufs-image-receive"
    fi
    count=0
    while :; do
        read -r uptime idle </proc/uptime || return 1
        watchdog_tick "$uptime" || :
        ufs_runtime_tick || :
        emit "SHIBA_MAINLINE_ALIVE trial=$trial uptime=$uptime"
        state=$(bb cat /sys/class/udc/11210000.usb/state)
        rx=$(bb cat "/sys/class/net/$netif/statistics/rx_packets")
        tx=$(bb cat "/sys/class/net/$netif/statistics/tx_packets")
        emit "SHIBA_RNDIS_STATE trial=$trial udc=$state rx=$rx tx=$tx uptime=$uptime"
        [ "$count" -ne 1 ] || start_host_probe
        snapshot_process init 1
        snapshot_process ssh "$ssh_pid"
        snapshot_process probe "$probe_pid"
        snapshot_process storage "$ufs_worker_pid"
        count=$((count+1))
        bb sleep 5
    done
}

if ! ufs_debug_main "$@"; then
    emit 'SHIBA_UFS_INIT_ERROR phase=startup'
    while :; do bb sleep 5; done
fi
