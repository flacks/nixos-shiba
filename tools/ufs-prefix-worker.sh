#!/bin/busybox sh
# PID1 owns this worker. No timeout, pipeline, SSH session or automatic retry.
set -u
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }
emit() { echo "<6>$*" >/dev/kmsg; }
trial=mainline-ufs-bounded-write-73
test "${SHIBA_DEBUG_TRIAL:-}" = "$trial" || exit 1
bb mkdir /run/ufs-prefix || exit 1
# Parent cancellation must not publish completion while the child still runs.
# The C producer installs its own abort handlers and restores after ioctl return.
trap '' HUP INT TERM
emit "SHIBA_UFS_PREFIX_STARTED trial=$trial"
before_rc=1
transaction_rc=-1
after_rc=-1
/bin/sh /libexec/ufs-prefix-preflight.sh before >/run/ufs-prefix/before.log 2>&1
before_rc=$?
if [ "$before_rc" -eq 0 ]; then
    emit "SHIBA_UFS_PREFIX_WRITER_BEGIN trial=$trial"
    /bin/shiba-ufs-prefix >/run/ufs-prefix/transaction.jsonl 2>&1
    transaction_rc=$?
    # A foreground return, not a network timeout, retires the sole producer.
    emit "SHIBA_UFS_PREFIX_WRITER_RETURN trial=$trial rc=$transaction_rc"
    /bin/sh /libexec/ufs-prefix-preflight.sh after >/run/ufs-prefix/after.log 2>&1
    after_rc=$?
fi
accepted=false
status=1
if [ "$before_rc" -eq 0 ] && [ "$transaction_rc" -eq 0 ] && [ "$after_rc" -eq 0 ]; then
    accepted=true
    status=0
fi
for log in /run/ufs-prefix/before.log /run/ufs-prefix/transaction.jsonl /run/ufs-prefix/after.log; do
    if [ -f "$log" ]; then
        while IFS= read -r row; do emit "SHIBA_UFS_PREFIX_RECORD trial=$trial $row"; done <"$log"
    fi
done
printf '{"trial":"%s","before_exit":%d,"transaction_exit":%d,"after_exit":%d,"accepted":%s}\n' \
    "$trial" "$before_rc" "$transaction_rc" "$after_rc" "$accepted" >/run/ufs-prefix/result.tmp || exit 1
bb mv /run/ufs-prefix/result.tmp /run/ufs-prefix/result.json || exit 1
emit "SHIBA_UFS_PREFIX_COMPLETE trial=$trial accepted=$accepted before=$before_rc transaction=$transaction_rc after=$after_rc"
exit "$status"
