# Fixed boot_a image-restore worker

The worker prepares the recovery half of the physical-filesystem test. It is
not an installer and has not run on the phone. The separate fresh RAM kernel
must enable READ_ONLY and IMAGE_RESTORE_TEST with all other write modes off.
Profile: `mainline-ufs-image-restore-v1`; kernel release:
`7.3.0-rc7-shiba-ufs-restore1`. No caller target or backup path is accepted.

## Transaction

The program closes inherited watchdog fd3, requires the exact root/cohort/release
and CAP_SYS_RAWIO, then consumes a one-use lease in root-owned mode0700
`/run/ufs-image-restore`. It reads `boot-a.original` into RAM: exactly64MiB,
root-owned regular mode0400, one hard link, on tmpfs. Before any data command,
the engine verifies its source-pinned stage72 SHA256:
`1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478`.
Do not put the backup itself in Git or Nix store.

The fixed `/dev/sda` descriptor is opened read-only/exclusive and kept through
all commands. Its device, RO flag, capacity and logical/physical block size are
checked. The preflight script additionally checks exact boot_a/sda13 geometry,
controller/driver/root compatibles, four LUNs/62 partitions, all disks/partitions
RO, no holders/storage mounts/swap, actual kernel config and live queue limits.
Both guards run before the first read and again before restoration. Admission
must begin before uptime600s; the script accepts no arguments.

A complete raw READ16 stream hashes boot_a. If the optional RAM mode0400
`ciphertext.sha256` is exactly64 lowercase hex characters plus LF, its match
proves the ciphertext survived into this fresh kernel. Missing, malformed or
mismatched evidence makes persistence/acceptance false while allowing restoration
of a valid original. A failed retired pre-read also cannot suppress restoration.

Restore issues1024 synchronous no-option WRITE16 commands, each64KiB/count16,
ascending through native4096-byte LBA[153478,169862). One aligned64KiB buffer is
reused for reads and copies of every original chunk. This size is already used
by the qualified prefix transport and fits the128-segment host without relying
on merging256 pages for a1MiB request. Then issue one checked whole-LUN SYNC10
and independently raw-read/hash the entire64MiB again.

No userspace command retries, close/reopen, alarm or competing restoration.
The pinned SG_IO kernel path waits for command/EH completion and unmaps/frees the
request before returning. Every ioctl return, errno, SCSI status, residual and
sense field is retained. Diagnostics are buffered in RAM until commands finish.
A full output pipe cannot interrupt the I/O stream. The worker records command
failure even when media bytes later match. Flush and readback are both required.

Cancellation observed before the first write prevents it, including cancellation
during final preflight. Once a write is attempted, complete this one finite
restore stream and final checks even after cancellation or retired command
errors; report interrupted/failed rather than restarting. This does not guarantee
progress through a stuck command, power loss, watchdog reset or exhausted kernel
budget. Closing future kernel admissions does not retire earlier I/O.

## Evidence and remaining work

Host tests execute the actual C engine against a private64MiB media model and the
actual bounded Linux policy, plus the actual SG_IO adapter with modeled ioctl
responses and the actual shell preflight with modeled kernel metadata. Native
package checks execute the RAM engine/CDB contract, transport and preflight
models; they do not claim native kernel admission or physical UFS execution.
The program also refuses wrong-cohort/argument runs before target access.

Package output `packages.aarch64-linux.ufs-image-restore-worker` builds only
natively; it installs the binary and the unchanged initramfs-layout preflight
script. It does not supply a kernel, receiver, PID1 launch integration or boot
image. Future packing must include its ELF closure and exact `/bin`/`/libexec`
paths. Do not run an aarch64 output locally or under emulation.

Native qualification passed on Pyrocene on2026-10-31 from source4c2496f.
Output: `/nix/store/isgkby4qaawsrm5rrkxnw6yg8pp46gsj-shiba-ufs-image-restore-worker-1`.
The72,456-byte AArch64 binary SHA256 is
`2ef4d339ed82663a9ad2fb70c8c21a98d9e7f93a7277ca48512afbd17d370279`.
All package checks above passed natively; preflight script bytes are unchanged.
Evidence: artifacts/ufs-image-restore-worker-20261031/native-package-2/.
Attempt1 stopped during source unpacking because BusyBox shadowed coreutils cp;
the package keeps BusyBox off PATH and invokes it explicitly. No worker ran in
that failed build. Both build handles are terminal; no phone action occurred.

The [physical-filesystem worker](ufs-filesystem-worker.md) is also implemented,
reviewed and natively qualified, as is the separate
[receiver/PID1 source](ufs-image-receiver.md). Remaining before hardware:
exact profile configs, packed closure, both
reviewed/frozen images, a concrete restore-only failure route, and new approval
for the full64MiB write scope. Stage81's final GrapheneOS B return is still
pending. No new phone action was part of this source slice.
