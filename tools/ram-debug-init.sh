#!/bin/busybox sh
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }
emit() { echo "<6>$*" >/dev/kmsg; }

. /lib/ram-debug-runtime.sh

# Empty mode preserves existing packed trials without a new library dependency.
watchdog_mode_allowed() {
    case "$1:$2:$3" in
        :mainline-ram-crypto-80:*) return 1 ;;
        :*) return 0 ;;
        core78:mainline-ufs-read-only-71:1|core79:mainline-ufs-read-only-71:1) return 0 ;;
        core80:mainline-ram-crypto-80:1) return 0 ;;
        *) return 1 ;;
    esac
}

ramcrypto_worker_allowed() {
    case "$1:$2:$3:$4" in
        core80:mainline-ram-crypto-80:1:1) return 0 ;;
        *) return 1 ;;
    esac
}

watchdog_runtime_step() {
    case "$watchdog_mode" in
        core78|core80) watchdog_tick "$1" || : ;;
        core79)
            watchdog_tick "$1" || :
            watchdog_observe_after_stop || :
            ;;
        *) return 1 ;;
    esac
}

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

bb mount -t devtmpfs devtmpfs /dev
bb mount -t proc proc /proc
bb mount -t sysfs sysfs /sys
bb mkdir -p /dev/pts /run/ssh /tmp
bb chmod 1777 /tmp
bb mount -t devpts -o mode=620,ptmxmode=666 devpts /dev/pts
bb ip link set lo up
netif=
ssh_pid=
probe_pid=
trial=${SHIBA_DEBUG_TRIAL:-mainline-ram-debug-68}
case "$trial" in
    mainline-ram-debug-68) usb_serial=shiba-debug68 ;;
    mainline-ufs-read-only-71) usb_serial=shiba-ufs71 ;;
    mainline-ufs-bounded-write-73) usb_serial=shiba-ufs73 ;;
    mainline-ufs-block-write-75) usb_serial=shiba-ufs75 ;;
    mainline-ram-crypto-80) usb_serial=shiba-crypto80 ;;
    *) trial=invalid; usb_serial=shiba-invalid ;;
esac
export SHIBA_DEBUG_TRIAL=$trial
watchdog_mode=${SHIBA_DEBUG_WATCHDOG:-}
watchdog_init_pid=0
if [ -n "$watchdog_mode" ]; then
    IFS=' ' read -r watchdog_init_pid watchdog_init_stat </proc/self/stat || :
fi
if ! watchdog_mode_allowed "$watchdog_mode" "$trial" "$watchdog_init_pid"; then
    emit "SHIBA_WATCHDOG_MODE_ERROR phase=mode-trial-pid"
    while :; do bb sleep 5; done
fi
if [ -n "$watchdog_mode" ]; then
    if [ ! -r /lib/watchdog-runtime.sh ]; then
        emit "SHIBA_WATCHDOG_MODE_ERROR phase=missing-library"
        while :; do bb sleep 5; done
    fi
    . /lib/watchdog-runtime.sh
    case "$watchdog_mode" in
        core78) emit "SHIBA_MAINLINE_VARIANT variant=mainline-watchdog-core-78" ;;
        core79) emit "SHIBA_MAINLINE_VARIANT variant=mainline-watchdog-expiry-79" ;;
        core80) emit "SHIBA_MAINLINE_VARIANT variant=mainline-ram-crypto-80" ;;
    esac
fi
emit "SHIBA_MAINLINE_INIT_REACHED trial=$trial release=$(bb uname -r)"
emit "SHIBA_USB_RNDIS_INIT trial=$trial"
bb mkdir -p /run/usb-proof
printf 'SHIBA_RNDIS_PROOF trial=%s release=%s\n' "$trial" "$(bb uname -r)" >/run/usb-proof/proof.txt

if [ "$trial" = mainline-ufs-bounded-write-73 ]; then
    /bin/sh /libexec/ufs-prefix-worker.sh >/run/ufs-prefix-worker.log 2>&1 &
    emit "SHIBA_UFS_PREFIX_SUPERVISOR trial=$trial pid=$!"
fi

if [ "$trial" = mainline-ufs-block-write-75 ]; then
    /bin/sh /libexec/ufs-block-worker.sh >/run/ufs-block-worker.log 2>&1 &
    emit "SHIBA_UFS_BLOCK_SUPERVISOR trial=$trial pid=$!"
fi

if bb mount -t configfs configfs /sys/kernel/config; then
    attempt=0
    while [ ! -e /sys/class/udc/11210000.usb ] && [ "$attempt" -lt 15 ]; do
        bb sleep 1
        attempt=$((attempt + 1))
    done
    if [ -e /sys/class/udc/11210000.usb ] && setup_rndis /sys/kernel/config 11210000.usb; then
        emit "SHIBA_RNDIS_BOUND trial=$trial udc=11210000.usb"
        netif=$(bb cat /sys/kernel/config/usb_gadget/shiba/functions/rndis.usb0/ifname)
        case "$netif" in
            usb[0-9]*)
                if bb ip link set "$netif" up && bb ip addr add 172.16.88.2/30 dev "$netif"; then
                    emit "SHIBA_RNDIS_ADDRESS trial=$trial netif=$netif target=172.16.88.2/30 host=172.16.88.1"
                    bb httpd -f -p 8080 -h /run/usb-proof &
                    emit "SHIBA_RNDIS_HTTP trial=$trial pid=$! proof=/proof.txt port=8080"
                    /bin/sh /libexec/ram-debug-sshd.sh >/run/ssh/server.log 2>&1 &
                    ssh_pid=$!
                    emit "SHIBA_DEBUG_SSH_STARTED trial=$trial pid=$ssh_pid"
                else
                    emit "SHIBA_RNDIS_ERROR trial=$trial phase=address"
                fi
                ;;
            *) emit "SHIBA_RNDIS_ERROR trial=$trial phase=netif"; netif= ;;
        esac
    else
        emit "SHIBA_RNDIS_ERROR trial=$trial phase=udc-or-bind"
        for path in /sys/class/udc/*; do
            [ -e "$path" ] && emit "SHIBA_UDC_PRESENT trial=$trial path=$path"
        done
    fi
else
    emit "SHIBA_RNDIS_ERROR trial=$trial phase=configfs"
fi

if { [ "$trial" = mainline-ufs-read-only-71 ] || [ "$trial" = mainline-ram-crypto-80 ]; } && [ -x /libexec/ufs-read-only-probe.sh ]; then
    bb timeout -s KILL 40 /bin/sh /libexec/ufs-read-only-probe.sh >/run/ufs-probe.log 2>&1 &
    emit "SHIBA_UFS_PROBE_STARTED trial=$trial pid=$!"
fi

if [ "$trial" = mainline-ufs-bounded-write-73 ] && [ -x /libexec/ufs-read-only-probe.sh ]; then
    bb timeout -s KILL 40 /bin/sh /libexec/ufs-read-only-probe.sh >/run/ufs-probe.log 2>&1 &
    emit "SHIBA_UFS_PROBE_STARTED trial=$trial pid=$!"
fi

if [ "$trial" = mainline-ufs-block-write-75 ] && [ -x /libexec/ufs-read-only-probe.sh ]; then
    # Keep even the independent inventory/boot_b reader after writer retirement.
    (
        while [ ! -f /run/ufs-block/result.json ]; do bb sleep 1; done
        bb timeout -s KILL 40 /bin/sh /libexec/ufs-read-only-probe.sh
    ) >/run/ufs-probe.log 2>&1 &
    emit "SHIBA_UFS_PROBE_STARTED trial=$trial pid=$!"
fi

if [ -n "$watchdog_mode" ]; then
    read uptime rest </proc/uptime
    watchdog_begin /sys/class/watchdog/watchdog0 /dev/watchdog0 /run/watchdog "$uptime" || :
fi

if [ "$trial" = mainline-ram-crypto-80 ]; then
    if ramcrypto_worker_allowed "$watchdog_mode" "$trial" "${wdt_owned:-0}" "${wdt_feeding:-0}"; then
        # The worker waits for each child; PID1 keeps feeding independently.
        /bin/sh /libexec/crypto-ram-worker.sh 3>&- >/run/crypto-ram-worker.log 2>&1 &
        emit "SHIBA_RAM_CRYPTO_SUPERVISOR trial=$trial pid=$!"
    else
        emit "SHIBA_RAM_CRYPTO_REFUSED gate=watchdog-owner"
    fi
fi

count=0
while :; do
    read uptime rest </proc/uptime
    if [ -n "$watchdog_mode" ]; then watchdog_runtime_step "$uptime" || :; fi
    emit "SHIBA_MAINLINE_ALIVE trial=$trial uptime=$uptime"
    if [ -n "$netif" ] && [ -e "/sys/class/net/$netif" ]; then
        state=$(bb cat /sys/class/udc/11210000.usb/state)
        rx=$(bb cat "/sys/class/net/$netif/statistics/rx_packets")
        tx=$(bb cat "/sys/class/net/$netif/statistics/tx_packets")
        emit "SHIBA_RNDIS_STATE trial=$trial udc=$state rx=$rx tx=$tx uptime=$uptime"
        if [ "$count" -eq 1 ]; then
            start_host_probe
        fi
    fi
    snapshot_process init 1
    snapshot_process ssh "$ssh_pid"
    snapshot_process probe "$probe_pid"
    count=$((count + 1))
    bb sleep 5
done
