# Sourced cold-reopen transaction. Definitions perform no I/O.
# The fixed device adapter supplies paths, read-only guards and ur_exec.
ufs_reopen_transaction() {
    [ "$#" = 0 ] || return 1
    ur_wrong_rejected=0; ur_unlocked=0; ur_fsck_ok=0
    ur_payload_match=0; ur_closed=0
    ur_crypto_attempted=0
    ufs_reopen_target_ok && ufs_reopen_map_absent && ufs_reopen_mount_absent || return 1

    ur_crypto_attempted=1
    if ur_exec /bin/cryptsetup open --readonly --type luks2 --key-file "$ur_home/wrong" \
        "$ur_target" "$ur_name" 2>"$ur_home/wrong.log"; then
        return 1
    else
        [ "$?" = 2 ] || return 1
    fi
    ur_exec /bin/busybox grep -qx 'No key available with this passphrase.' "$ur_home/wrong.log" || return 1
    ufs_reopen_target_ok && ufs_reopen_map_absent || return 1
    ur_wrong_rejected=1

    ur_exec /bin/cryptsetup open --readonly --type luks2 --key-file "$ur_home/key" \
        "$ur_target" "$ur_name" || return 1
    ufs_reopen_map_ok || return 1
    ur_unlocked=1
    ur_exec /bin/e2fsck -f -n "$ur_mapper" || return 1
    ufs_reopen_map_ok || return 1
    ur_fsck_ok=1
    ur_exec /bin/busybox mount -t ext4 -o ro,noload,nodev,nosuid,noexec \
        "$ur_mapper" "$ur_mount" || return 1
    ufs_reopen_mount_ok || return 1
    ur_exec /bin/busybox cmp -s "$ur_home/payload" "$ur_mount/proof.dat" || return 1
    ur_payload_match=1
    ur_exec /bin/busybox umount "$ur_mount" || return 1
    ufs_reopen_mount_absent && ufs_reopen_map_ok || return 1
    ur_exec /bin/cryptsetup close "$ur_name" || return 1
    ufs_reopen_target_ok && ufs_reopen_map_absent && ufs_reopen_mount_absent || return 1
    ur_closed=1
}
