# Source-only readback command for an authenticated fresh restore-profile SSH.
# Its caller owns phase admission, boot identity, deadline and writer retirement.
ufs_host_readback() (
    set -eu
    umask 077
    export PATH=/bin
    bb() { /bin/busybox "$@"; }
    test "$#" = 1 || return 64
    case "$1" in gate) hr_unused=true;; after) hr_unused=false;; *) return 64;; esac
    test "$(bb id -u)" = 0 || return 1
    test "$(bb uname -r)" = 7.3.0-rc7-shiba-ufs-restore1 || return 1
    export SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1
    case "$(bb stat -f -c %t /run)" in 1021994|858458f6) ;; *) return 1;; esac
    hr_home=/run/shiba-ufs-host-readback
    hr_restore=/run/ufs-image-restore
    # Reserve the RAM read before any direct UFS read. A lost response cannot
    # cause the same boot to repeat it or overwrite an earlier partial result.
    bb mkdir "$hr_home" || return 1
    hr_assets() {
        if test "$hr_unused" = true; then
            for name in receive-once transport-once boot-a.incoming boot-a.original ciphertext.incoming ciphertext.sha256 ready.incoming ready; do
                test ! -e "$hr_restore/$name" && test ! -L "$hr_restore/$name" || return 1
            done
        else
            for name in receive-once transport-once; do
                test -f "$hr_restore/$name" && test ! -L "$hr_restore/$name" &&
                    test "$(bb stat -c '%u:%a:%h:%s' "$hr_restore/$name")" = 0:600:1:0 || return 1
            done
            for pair in boot-a.original:67108864 ready:28; do
                name=${pair%:*}; size=${pair#*:}
                test -f "$hr_restore/$name" && test ! -L "$hr_restore/$name" &&
                    test "$(bb stat -c '%u:%a:%h:%s' "$hr_restore/$name")" = "0:400:1:$size" || return 1
            done
            test "$(bb cat "$hr_restore/ready")" = SHIBA_UFS_IMAGE_RECEIVED_V1
        fi
    }
    hr_preflight() {
        # Keep the qualified preflight unchanged, including its <600s age gate.
        # A late/failed read is incomplete proof; this command never writes UFS.
        /bin/sh /libexec/ufs-image-restore-preflight.sh >"$hr_home/preflight-$1.json" || return 1
        bb grep -qx '{"kind":"preflight","accepted":true}' "$hr_home/preflight-$1.json"
    }
    hr_assets || return 1
    hr_preflight before || return 1
    bb dd if=/dev/sda13 "of=$hr_home/image" bs=4096 count=16384 iflag=direct 2>"$hr_home/dd.stderr" || return 1
    test "$(bb stat -c %s "$hr_home/image")" = 67108864 || return 1
    bb chmod 0400 "$hr_home/image" || return 1
    hr_preflight after || return 1
    hr_assets || return 1
    digest=$(bb sha256sum "$hr_home/image") || return 1
    digest=${digest%% *}
    case "$digest" in *[!0-9a-f]*) return 1;; esac
    test "${#digest}" = 64 || return 1
    printf '{"original_sha256":"%s","bytes":67108864,"read_only":true,"receiver_unused":%s}\n' "$digest" "$hr_unused"
)
