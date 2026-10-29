#!/bin/busybox sh
# RAM-only host identity. Owner authorization contains public keys only.
set -eu
umask 077
export PATH=/bin
bb() { /bin/busybox "$@"; }
emit() { echo "<6>$*" >/dev/kmsg; }
trial=${SHIBA_DEBUG_TRIAL:-mainline-ram-debug-68}
if [ "$trial" = mainline-ufs-bounded-write-73 ]; then
    emit "SHIBA_DEBUG_SSH trial=$trial phase=waiting-for-local-writer"
    while [ ! -f /run/ufs-prefix/result.json ]; do bb sleep 1; done
fi
if [ "$trial" = mainline-ufs-block-write-75 ]; then
    emit "SHIBA_DEBUG_SSH trial=$trial phase=waiting-for-local-writer"
    while [ ! -f /run/ufs-block/result.json ]; do bb sleep 1; done
fi
test -s /etc/shiba/authorized_keys
bb mkdir -p /run/ssh /root/.ssh
bb chmod 0700 /run/ssh /root /root/.ssh
bb cp /etc/shiba/authorized_keys /root/.ssh/authorized_keys
bb chmod 0600 /root/.ssh/authorized_keys
emit "SHIBA_DEBUG_SSH trial=$trial phase=keygen"
/bin/dropbearkey -t ed25519 -f /run/ssh/hostkey >/run/ssh/keygen.log 2>&1
/bin/dropbearkey -y -f /run/ssh/hostkey >/run/ssh/host-public-key
while IFS= read -r line; do
    case "$line" in
        ssh-ed25519\ *) emit "SHIBA_DEBUG_SSH_HOST_KEY trial=$trial key=$line" ;;
        Fingerprint:*) emit "SHIBA_DEBUG_SSH_FINGERPRINT trial=$trial $line" ;;
    esac
done </run/ssh/host-public-key
emit "SHIBA_DEBUG_SSH trial=$trial phase=exec address=172.16.88.2 port=22"
exec /bin/dropbear -F -E -s -j -k -r /run/ssh/hostkey \
    -P /run/ssh/dropbear.pid -p 172.16.88.2:22
