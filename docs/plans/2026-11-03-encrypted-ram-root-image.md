# Construct the complete disposable encrypted RAM root

Use the qualified A11 generated ext4 image, its expected SHA256 and generation.
The source stays read-only in the Nix store. A host-only helper creates a new
regular file in a private `/dev/shm` directory; it accepts no block-device target.
Root privileges are needed for its temporary loop/device-mapper activation.

1. Verify the source identity/hash/size and read-only fsck. Require a new output
   directory under an operator-owned private parent. Reserve a durable admission
   record before formatting. Create the recipient directory as the operator,
   require that owner/private mode/empty contents after opening, and never chown
   a directory. Pin directory FDs; create only exclusive new files, and hash or
   chown only their held FDs. Reject pathname replacement at success.
   Use fixed LUKS2 AES-XTS/512-byte sectors, 16 MiB
   data offset and a bounded Argon2id policy suitable for this prototype.
2. Generate a disposable printable credential in a sealed anonymous descriptor.
   It never appears in argv, environment or logs. Only the private operator
   output retains the test credential, outside Git/Nix, for the later RAM boot.
   This image contains the generated public system, not existing user data.
3. Open one unique mapping and verify its DM UUID and loop backing inode before
   copying the complete raw filesystem. Flush that mapping and close it once.
   Independently reopen read-only, hash every plaintext byte and run fsck -f -n.
4. Prove mapping/loop retirement before deleting the RAM backing file. On an
   ambiguous helper or cleanup failure, retain the owned RAM directory and record;
   never reuse or automatically replay a failed transaction.
5. Freeze a single-link read-only ciphertext copy and synced manifest in the
   private operator output. Record actual offset/size and expected generation.
   First test the same helper with a disposable 64 MiB ext4 source, then use
   the exact qualified complete system image.

No mount, phone command, partition format, firmware or existing LUKS keyslot
operation belongs in this helper. A successful host reopen is not Shiba cold
persistence or a Mobile boot. The concrete boot/delivery/unlock/recovery packet
still needs independent review and its own hardware scope.

The helper has one 300-second operation budget plus a 20-second cleanup reserve.
The privileged fixture runs it in an exclusive systemd unit with a 30-second
startup acknowledgment, RuntimeMaxSec 360 seconds and a 400-second client budget.
The unit uses the NixOS system tool PATH explicitly; the manager's own PATH lacks cryptsetup.
A startup wrapper waits on an inherited admission pipe; only the matching active
unit/PID acknowledgment permits GO. Unacknowledged startup closes that gate,
retires the client and retains an uncertain fixture without a retirement claim.
For acknowledged starts, retire the submitting client first, then stop the exact
unit and prove its cgroup empty/MainPID zero before another case or deletion.
A setsid descendant is included in the timeout control.
