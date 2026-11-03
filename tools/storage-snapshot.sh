#!/bin/busybox sh
# Fixed metadata reads into RAM. The authenticated host supplies reviewed geometry.
set -eu
umask 077
export PATH=/bin LC_ALL=C SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1
bb() { /bin/busybox "$@"; }
test "$#" = 0
test "$(bb id -u)" = 0
test "$(bb uname -r)" = 7.3.0-rc7-shiba-ufs-restore1
case "$(bb stat -f -c %t /run)" in 1021994|858458f6) ;; *) exit 1 ;; esac
work=/run/shiba-storage-snapshot
restore=/run/ufs-image-restore
# An exclusive directory consumes the capture before the first direct read.
bb mkdir "$work"
cat_expected() {
    bb cat >"$work/expected" <<'SHIBA_STORAGE_GEOMETRY_END'
@SHIBA_STORAGE_EXPECTED_BLOCKS@
SHIBA_STORAGE_GEOMETRY_END
}
cat_expected
receiver_unused() {
    for name in receive-once transport-once boot-a.incoming boot-a.original ciphertext.incoming ciphertext.sha256 ready.incoming ready; do
        test ! -e "$restore/$name" && test ! -L "$restore/$name" || return 1
    done
}
geometry() {
    for path in /sys/class/block/sd*; do
        test -e "$path" || continue
        read -r ro <"$path/ro" || return 1
        read -r size <"$path/size" || return 1
        start=0
        label=-
        if test -e "$path/partition"; then
            read -r start <"$path/start" || return 1
            labels=0
            while IFS='=' read -r key value; do
                if test "$key" = PARTNAME; then
                    labels=$((labels + 1))
                    label=$value
                fi
            done <"$path/uevent" || return 1
            test "$labels" = 1 || return 1
        fi
        printf '%s %s %s %s %s\n' "${path##*/}" "$ro" "$start" "$size" "$label" || return 1
    done
}
preflight() {
    receiver_unused || return 1
    /bin/sh /libexec/ufs-image-restore-preflight.sh >"$work/preflight-$1.json" || return 1
    bb grep -qx '{"kind":"preflight","accepted":true}' "$work/preflight-$1.json" || return 1
    geometry >"$work/geometry-$1" || return 1
    bb cmp "$work/expected" "$work/geometry-$1" || return 1
    test -b /dev/sda3 || return 1
    test "$(bb stat -c %t:%T /dev/sda3)" = 8:3 || return 1
}
preflight before
worker_pid=$$
read -r process_stat <"/proc/$$/stat"
process_fields=${process_stat##*) }
set -- $process_fields
test "$#" -ge 20
shift 19
start_tick=$1
case "$start_tick" in ''|0*|*[!0-9]*) exit 1 ;; esac
for copy in 1 2; do
    bb dd if=/dev/sda "of=$work/gpt-primary-$copy.bin" bs=4096 skip=0 count=6 iflag=direct 2>"$work/primary-$copy.stderr"
done
for copy in 1 2; do
    bb dd if=/dev/sda "of=$work/gpt-backup-$copy.bin" bs=4096 skip=62436347 count=5 iflag=direct 2>"$work/backup-$copy.stderr"
done
for copy in 1 2; do
    bb dd if=/dev/sda3 "of=$work/misc-$copy.bin" bs=4096 skip=0 count=16 iflag=direct 2>"$work/misc-$copy.stderr"
done
for region in gpt-primary gpt-backup misc; do
    bb cmp "$work/$region-1.bin" "$work/$region-2.bin"
done
preflight after
inventory_digest=$(bb sha256sum "$work/expected")
inventory_digest=${inventory_digest%% *}
printf '{"kind":"shiba-storage-snapshot-v1","worker_pid":%s,"start_tick":"%s","inventory_sha256":"%s","files":{' "$worker_pid" "$start_tick" "$inventory_digest"
separator=
for pair in gpt-primary-1.bin:24576 gpt-primary-2.bin:24576 gpt-backup-1.bin:20480 gpt-backup-2.bin:20480 misc-1.bin:65536 misc-2.bin:65536; do
    name=${pair%:*}
    size=${pair#*:}
    test "$(bb stat -c %s "$work/$name")" = "$size"
    bb chmod 0400 "$work/$name"
    digest=$(bb sha256sum "$work/$name")
    digest=${digest%% *}
    case "$digest" in *[!0-9a-f]*) exit 1 ;; esac
    test "${#digest}" = 64
    printf '%s"%s":{"bytes":%s,"sha256":"%s"}' "$separator" "$name" "$size" "$digest"
    separator=,
done
printf '}}\n'
