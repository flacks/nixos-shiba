#!/bin/busybox sh
# One fixed read-only reopen; no target, password or command arguments.
set -u
umask 077
export PATH=/bin LC_ALL=C
[ "$#" = 0 ] || exit 64
[ "${SHIBA_DEBUG_TRIAL:-}" = mainline-ufs-image-restore-v1 ] || exit 78
exec 3>&-
bb() { /bin/busybox "$@"; }
emit() { echo "<6>$*" >/dev/kmsg; }
. /lib/ufs-reopen-policy.sh
. /lib/ufs-reopen-transaction.sh
. /lib/ufs-reopen-device.sh
ufs_reopen_main
