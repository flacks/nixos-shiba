#!/bin/busybox sh
# One fixed physical filesystem fixture; no target or password arguments.
set -u
umask 077
export PATH=/bin LC_ALL=C
[ "$#" = 0 ] || exit 64
[ "${SHIBA_DEBUG_TRIAL:-}" = mainline-ufs-filesystem-v1 ] || exit 78
exec 3>&-
bb() { /bin/busybox "$@"; }
emit() { echo "<6>$*" >/dev/kmsg; }
. /lib/ufs-filesystem-policy.sh
. /lib/ufs-filesystem-transaction.sh
. /lib/ufs-filesystem-device.sh
fscrypto_main
