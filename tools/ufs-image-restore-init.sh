#!/bin/busybox sh
[ "$#" = 0 ] || exit 64
export SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1
export SHIBA_DEBUG_WATCHDOG=core_ufs1
exec /bin/sh /libexec/ufs-debug-init.sh
