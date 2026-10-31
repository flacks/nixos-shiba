# Sourced transaction. The worker supplies fixed paths, real guards and fc_exec;
# Tests replace command/kernel responses; the device adapter waits synchronously.
# Physical target selection is fixed by the entry point, never a caller argument.
fscrypto_transaction() {
    fscrypto_target_ok && fscrypto_map_absent && fscrypto_can_format || return 1
    fc_format_attempted=1
    fc_exec /bin/cryptsetup luksFormat --batch-mode --type luks2 \
        --cipher aes-xts-plain64 --key-size 512 --pbkdf argon2id \
        --pbkdf-memory 32768 --pbkdf-parallel 1 --pbkdf-force-iterations 4 \
        --key-file "$fc_home/key" "$fc_target" || return 1
    fscrypto_target_ok && fscrypto_map_absent || return 1
    fc_exec /bin/cryptsetup open --type luks2 --key-file "$fc_home/key" \
        "$fc_target" "$fc_name" || return 1
    fscrypto_map_ok || return 1
    fc_exec /bin/mke2fs -t ext4 -b 4096 -m 0 \
        -E nodiscard,lazy_itable_init=0,lazy_journal_init=0 "$fc_mapper" || return 1
    fscrypto_map_ok || return 1
    fc_exec /bin/busybox mount -t ext4 -o nodev,nosuid,noexec \
        "$fc_mapper" "$fc_mount" || return 1
    fscrypto_mount_ok || return 1
    fc_exec /bin/busybox cp "$fc_home/payload" "$fc_mount/proof.dat" || return 1
    fc_exec /bin/busybox sync -f "$fc_mount/proof.dat" || return 1
    fc_exec /bin/busybox cmp -s "$fc_home/payload" "$fc_mount/proof.dat" || return 1
    fc_exec /bin/busybox umount "$fc_mount" || return 1
    fscrypto_mount_absent && fscrypto_map_ok || return 1
    fc_exec /bin/cryptsetup close "$fc_name" || return 1
    fscrypto_map_absent && fscrypto_target_ok || return 1

    # Authentication failure must leave no mapping. An existing/broken mapping
    # or another error is not evidence of wrong-password rejection.
    if fc_exec /bin/cryptsetup open --type luks2 --key-file "$fc_home/wrong" \
        "$fc_target" "$fc_name" 2>"$fc_home/wrong.log"; then
        return 1
    else
        [ "$?" = 2 ] || return 1
    fi
    fc_exec /bin/busybox grep -qx 'No key available with this passphrase.' "$fc_home/wrong.log" || return 1
    fscrypto_map_absent && fscrypto_target_ok || return 1
    fc_exec /bin/cryptsetup open --type luks2 --key-file "$fc_home/key" \
        "$fc_target" "$fc_name" || return 1
    fscrypto_map_ok || return 1
    fc_exec /bin/e2fsck -f -n "$fc_mapper" || return 1
    fscrypto_map_ok || return 1
    fc_exec /bin/busybox mount -t ext4 -o nodev,nosuid,noexec \
        "$fc_mapper" "$fc_mount" || return 1
    fscrypto_mount_ok || return 1
    fc_exec /bin/busybox cmp -s "$fc_home/payload" "$fc_mount/proof.dat" || return 1
    fc_exec /bin/busybox umount "$fc_mount" || return 1
    fscrypto_mount_absent && fscrypto_map_ok || return 1
    fc_exec /bin/cryptsetup close "$fc_name" || return 1
    fscrypto_map_absent
}
