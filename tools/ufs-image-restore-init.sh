#!/bin/busybox sh
# Linux forwards unknown bare boot options to PID1. Ignore those arguments;
# the diagnostic child always receives the fixed, argument-free entry below.
export SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1
export SHIBA_DEBUG_WATCHDOG=core_ufs1
exec /bin/sh /libexec/ufs-debug-init.sh
