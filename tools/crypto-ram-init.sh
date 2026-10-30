#!/bin/busybox sh
export SHIBA_DEBUG_TRIAL=mainline-ram-crypto-80
export SHIBA_DEBUG_WATCHDOG=core80
exec /bin/sh /libexec/ram-debug-init.sh
