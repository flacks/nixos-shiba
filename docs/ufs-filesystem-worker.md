# Fixed encrypted physical-filesystem fixture

This worker prepares the write half of the UFS filesystem test. It accepts no
target/password arguments and is intended only for the paired diagnostic RAM
images, not installation. It has not run on the Pixel. Profile
`mainline-ufs-filesystem-v1`, release `7.3.0-rc7-shiba-ufs-fs1`, fixed target
`/dev/sda13`/boot_a. GrapheneOS B and all other data extents remain outside the
transport write interval. No full 64 MiB phone-write approval exists yet.

## Preparation and transaction

The direct PID1 child closes inherited watchdog fd3 and verifies root/kernel,
PID1 watchdog ownership/status and a fresh private RAM directory. It creates an
owned 128 MiB tmpfs workspace and public disposable key/wrong-key/payload fixtures.
The storage preflight requires the filesystem guard alone, normal LUN0 WP=0,
other LUNs RO, four LUNs/62 partitions, unique boot_a/sda13, exact controller,
geometry/block sizes, no holders/storage mounts/swap and valid queue/config.
Other LUN0 partitions may present writable; the transport rejects their writes.

Before formatting, read the full 64 MiB target with O_DIRECT and compare its SHA:
`1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478`.
Reject stale/short/unverified preimages. Durable backups remain off-device;
remove only this verified private RAM readback to leave scratch space. Recheck
metadata and sample uptime after preflight before format admission; require
less than 600s. Cleanup and diagnostic reads keep working after that cutoff.

Mark format attempted before calling LUKS2 format. Use the qualified RAM
transaction's AES-XTS/Argon2id fixture and normal locking. Open the physical LUKS
container, create ext4 with explicit nodiscard and eager inode/journal metadata,
mount/copy/sync/compare, unmount/close, check the specific wrong-password refusal,
then reopen/fsck/remount/compare and close again. Mapper guards bind the exact
LUKS2 name, physical slave, devt, range/type and mount identity before operations.

External commands return in the foreground; no timeout or kill is used. Format,
data commands and the one-use raw flush are not retried. Cleanup may make one
guarded unmount/close attempt after a retired failed transaction inverse when
the remaining resource is positively identified as owned. The original error
is retained. A foreign or failed resource causes failure, not forced cleanup.
Signals cannot cause publication while an outstanding foreground child remains.
A fresh kernel is still required to retire all producers before raw restoration.

## Checkpoint and evidence

After a possible format, successful physical cleanup permits one fixed checked
whole-LUN SYNC10 helper, even if the transaction failed. The helper requires the
exact profile, root/CAP_SYS_RAWIO, private RAM one-use lease, fixed whole-LUN fd
identity and successful storage preflight. It opens sda read-only/exclusive and
records the complete returned SCSI status/residual/sense. No retry or reopen.
This explicit command is needed because WCE=0 can make ordinary sync emit none.
The helper does not impose a new start cutoff on this post-write checkpoint.

Only a successful flush allows the next complete direct target read/hash.
Keep the owned RAM tmpfs and ciphertext file for host comparison; no persistent
filesystem or mapper may remain for an accepted result. Publish a mode 0400,
65-byte `ciphertext.sha256`, plus preparation/transaction/cleanup/flush/hash
statuses, format_attempted, restoration_required and overall acceptance.
A later successful readback never erases an earlier failure. This file feeds the
fresh restore kernel's expected-before hash; aggregate qualification must also
require the first worker's acceptance. It is not proof of a Mobile NixOS boot.

Tests execute actual shell/C logic with private files and explicit device,
crypto, mount, flush and direct-I/O adapters. They do not format a builder device,
expose loop/DM or qualify physical UFS. Native-only package output
`ufs-filesystem-worker` installs the helper and fixed-layout scripts.
[Receiver/PID1 source](ufs-image-receiver.md) is also natively qualified;
profile kernels, packed closure, paired images and a
concrete restore-only failure route remain before any phone test. Stage81's
GrapheneOS B return still needs the final ADB check. Keep both jig cables attached.

The first native package attempt compiled the helper and passed its 13 completion
controls plus 3 entry refusals, then exposed a test-isolation bug: two harnesses
rewrote `/run/...` but missed the bare `/run` filesystem query. The sandbox has
no `/run`. Their adapters now use private RAM paths for both forms and reject
unadapted host proc/sys/run arguments. Deterministic host reproductions failed
before the adapter fix and pass after it; production worker bytes are unchanged.
Corrected native attempt 2 passed all 169 maintained checks on Pyrocene on
2026-10-31 from reviewed source `5d944d9`. Explicit ARM builder, `--max-jobs 0`; no
kernel realization or phone action. Output:
`/nix/store/08qj8mkg4szn3g56l9ln7nszqj57rpjy-shiba-ufs-filesystem-worker-1`.
The 71,144-byte AArch64 helper SHA256 is
`8c341cf1fdbedff5e3a9273301c6751ecf9bc2f5f7b37cc946243240885c8b00`.
All five installed shell files match source exactly. Evidence:
artifacts/ufs-filesystem-worker-20261031/native-package-2/. Both build handles
are terminal; do not restart either consumed controller. This qualifies native
userspace compilation and private boundary models, not physical UFS or a boot
image. The separate restore worker is also natively qualified.
