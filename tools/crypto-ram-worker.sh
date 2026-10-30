#!/bin/busybox sh
# Fixed disposable RAM fixture. This entry point accepts no target or password.
set -u
umask 077
export PATH=/bin LC_ALL=C
[ "$#" = 0 ] || { printf 'SHIBA_RAM_CRYPTO_REFUSED gate=arguments\n' >&2; exit 64; }
[ "${SHIBA_DEBUG_TRIAL:-}" = mainline-ram-crypto-80 ] || {
    printf 'SHIBA_RAM_CRYPTO_REFUSED gate=trial\n' >&2; exit 78;
}
# A child must never inherit the PID1 watchdog capability.
exec 3>&-
bb() { /bin/busybox "$@"; }
emit() { echo "<6>$*" >/dev/kmsg; }
. /lib/crypto-ram-policy.sh

. /lib/crypto-ram-transaction.sh
. /lib/crypto-ram-device.sh
ramcrypto_main
