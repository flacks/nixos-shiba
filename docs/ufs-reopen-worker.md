# Fresh-kernel encrypted fixture reopen

`ufs-reopen-worker.sh` runs once in the separate read-only restore kernel,
before the original image receiver is used. Its only input is a canonical
`SHIBA_UFS_REOPEN_CIPHERTEXT_SHA256` from the preceding successful filesystem
checkpoint. The partition, mapper, public fixture keys, payload and all paths
are fixed. This remains a disposable 64 MiB fixture, not a Mobile NixOS root.

The entry closes inherited watchdog FD3 and rejects arguments or the wrong
trial. Before claiming its private RAM directory it requires a fresh restore
runtime, idle receiver, absent mapper/mount and active PID1 watchdog ownership.
Admission ends at 240 seconds uptime. The host separately reserves 400 seconds
of its unchanged 550-second traffic and 900-second feed windows before launch.

The transaction reads and hashes all ciphertext, rejects the wrong public key,
opens LUKS2 with `--readonly`, validates the exact RO mapper and sole slave,
runs `e2fsck -f -n`, mounts ext4 with `ro,noload,nodev,nosuid,noexec`, and compares
`proof.dat`. It then unmounts, closes, independently rechecks absence, reads and
hashes all ciphertext again, and unmounts RAM scratch. No formatter, filesystem
repair, discard or write-capable mapper/mount is admitted. The unchanged restore
preflight checks the entire storage inventory before and after the transaction.

Every child is synchronous. Failed preparation still reaches cleanup, but
matching metadata alone never establishes ownership: cleanup cannot remove an
existing mapper or mount when this attempt never reached a mapping operation.
The one-use claim and atomic result bind PID, process start tick and expected
digest. The report does not claim that its own producer has retired.

The host checks the actual foreground exit against that report, then executes
a separate read-only query. It checks the worker's process identity, scans for
live crypto helpers, validates absent mapper/mount/scratch, idle receiver and
the original restore preflight. Only a retired, clean attempt permits Linux
original upload. A negative content check can still restore the original;
missing or ambiguous retirement selects the existing firmware recovery path.
The original upload and fallback remain one-use actions. A skipped optional
reopen never blocks original recovery, but cannot qualify the reopen milestone.

Source qualification uses real shells, private RAM files and explicit kernel/
device models. The native ABI checks use archived qualified loader/BusyBox
bytes on Pyrocene; they expose no builder block device, DM control or mount.
The standalone `ufs-reopen-worker` Nix package installs these shell files for
the diagnostic initramfs. A shell overlay of an older qualified archive must be
recorded as an overlay, rather than as a realization of a new utility derivation.

Hardware acceptance still requires the new reviewed packet: fresh-kernel LUKS
unlock, fsck, mount/content, cleanup, unchanged ciphertext, normal Linux original
restoration and independent readback, current RNDIS/SSH/PTY and GrapheneOS B
return. Host/model success alone does not satisfy that requirement. Development
watchdog lifetime, root allocation, OTA ownership and the Mobile stage1/stage2
handoff remain separate work in the encrypted-root reuse map.
