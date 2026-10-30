# Sourced transaction. The worker supplies fixed paths, real guards and rc_exec;
# native tests replace only the external command/kernel-response boundaries.
ramcrypto_transaction() {
    ramcrypto_loop_ok || return 1
    rc_exec /bin/cryptsetup luksFormat --batch-mode --type luks2 \
        --cipher aes-xts-plain64 --key-size 512 --pbkdf argon2id \
        --pbkdf-memory 32768 --pbkdf-parallel 1 --pbkdf-force-iterations 4 \
        --key-file "$rc_home/key" "$rc_loop" || return 1
    ramcrypto_loop_ok && ramcrypto_map_absent || return 1
    rc_exec /bin/cryptsetup open --type luks2 --key-file "$rc_home/key" \
        "$rc_loop" "$rc_name" || return 1
    ramcrypto_map_ok || return 1
    rc_exec /bin/mke2fs -t ext4 -b 4096 -m 0 \
        -E lazy_itable_init=0,lazy_journal_init=0 "$rc_mapper" || return 1
    ramcrypto_map_ok || return 1
    rc_exec /bin/busybox mount -t ext4 -o nodev,nosuid,noexec \
        "$rc_mapper" "$rc_mount" || return 1
    ramcrypto_mount_ok || return 1
    rc_exec /bin/busybox cp "$rc_home/payload" "$rc_mount/proof.dat" || return 1
    rc_exec /bin/busybox sync -f "$rc_mount/proof.dat" || return 1
    rc_exec /bin/busybox cmp -s "$rc_home/payload" "$rc_mount/proof.dat" || return 1
    rc_exec /bin/busybox umount "$rc_mount" || return 1
    ramcrypto_mount_absent && ramcrypto_map_ok || return 1
    rc_exec /bin/cryptsetup close "$rc_name" || return 1
    ramcrypto_map_absent && ramcrypto_loop_ok || return 1

    # Authentication failure must leave no mapping. An existing/broken mapping
    # or another error is not evidence of wrong-password rejection.
    if rc_exec /bin/cryptsetup open --type luks2 --key-file "$rc_home/wrong" \
        "$rc_loop" "$rc_name" 2>"$rc_home/wrong.log"; then
        return 1
    else
        [ "$?" = 2 ] || return 1
    fi
    rc_exec /bin/busybox grep -qx 'No key available with this passphrase.' "$rc_home/wrong.log" || return 1
    ramcrypto_map_absent && ramcrypto_loop_ok || return 1
    rc_exec /bin/cryptsetup open --type luks2 --key-file "$rc_home/key" \
        "$rc_loop" "$rc_name" || return 1
    ramcrypto_map_ok || return 1
    rc_exec /bin/e2fsck -f -n "$rc_mapper" || return 1
    ramcrypto_map_ok || return 1
    rc_exec /bin/busybox mount -t ext4 -o nodev,nosuid,noexec \
        "$rc_mapper" "$rc_mount" || return 1
    ramcrypto_mount_ok || return 1
    rc_exec /bin/busybox cmp -s "$rc_home/payload" "$rc_mount/proof.dat" || return 1
    rc_exec /bin/busybox umount "$rc_mount" || return 1
    ramcrypto_mount_absent && ramcrypto_map_ok || return 1
    rc_exec /bin/cryptsetup close "$rc_name" || return 1
    ramcrypto_map_absent
}
