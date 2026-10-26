#!/bin/busybox sh
export PATH=/bin
/bin/busybox mount -t devtmpfs devtmpfs /dev
/bin/busybox mount -t proc proc /proc
/bin/busybox mount -t sysfs sysfs /sys
emit() {
    # Earlycon has no console tty; kmsg still reaches its printk sink.
    # A fresh fd per record also avoids the per-fd devkmsg burst limit.
    echo "<6>$*" >/dev/kmsg
}
trial=mainline-acpm-init-33
emit "SHIBA_MAINLINE_INIT_REACHED trial=$trial release=$(/bin/busybox uname -r)"
emit "SHIBA_ACPM_CAPTURE_INIT trial=$trial"
while :; do
    read uptime rest </proc/uptime
    emit "SHIBA_MAINLINE_ALIVE trial=$trial uptime=$uptime"
    /bin/busybox sleep 5
done
