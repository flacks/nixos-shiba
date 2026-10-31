# Private restore receiver and diagnostic PID1

The receiver supplies the RAM assets required by the separately qualified
[restore worker](ufs-image-restore-worker.md). The dedicated init also launches
the [filesystem worker](ufs-filesystem-worker.md). This is source integration;
it has not run on the Pixel or been packed into a new boot image. The original
RAM-crypto scripts and watchdog library are unchanged.

## Packet and readiness

Invoke the fixed no-argument /bin/shiba-ufs-image-receive over non-PTY,
authenticated SSH with the ephemeral host key pinned from UART. Authentication
is supplied by the existing Dropbear setup and host packet, not by the receiver
itself. It requires root and the exact restore trial/kernel release; stdin must
be a regular file, pipe or socket. It closes inherited fd3 and never opens a
block device. The original backup remains private and is transferred at runtime,
never embedded in Git or the Nix store.

Stdin is exactly 65 bytes of first-phase evidence, then 67,108,864 backup bytes,
then EOF. Evidence is 64 lowercase hexadecimal characters plus LF, or 64 hyphens
plus LF for unavailable evidence. Any other complete header loses evidence but
does not block a valid original. Truncation, excess input or a wrong original
hash prevents readiness. The source-pinned original SHA256 is
1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478.

The fixed /run/ufs-image-restore directory must be owned mode 0700 tmpfs. A
one-use lease and exclusive/no-follow incoming files prevent a second reception.
The helper streams and hashes with a 64 KiB buffer. After complete input, EOF,
hash and file checks, it closes and atomically renames mode 0400 boot-a.original
without replacement. It may similarly publish ciphertext.sha256; failure of
that optional publication still permits recovery. It publishes mode 0400 ready
last, containing exactly SHIBA_UFS_IMAGE_RECEIVED_V1 plus LF (28 bytes).

All data-file writes/descriptors retire before readiness. Holding EOF blocks
publication even after 64 MiB arrives; termination before that point leaves only
private incoming data. After publication, lost SSH output is ambiguous: PID1 may
already have started the restore. Never restart because an upload result or
observation timed out. Receiver acceptance proves RAM original readiness only;
it does not prove filesystem success, persistence or storage restoration.

## Dedicated init

The profile wrappers select core_ufs1 and exactly mainline-ufs-filesystem-v1 /
7.3.0-rc7-shiba-ufs-fs1 or mainline-ufs-image-restore-v1 /
7.3.0-rc7-shiba-ufs-restore1. Init requires root/PID1 and rejects mismatched pairs.
It reuses the qualified RNDIS setup verbatim, plus unchanged SSH/runtime/watchdog
helpers. Restore gets a fresh 128 MiB owned tmpfs before SSH is available.
RNDIS setup/address failure stops before watchdog/storage handoff.

PID1 opens and independently feeds the unchanged 900s watchdog harness. Once
ownership/feeding is verified, filesystem starts once; restore waits for an
owned mode 0400 ready/original metadata pair. Hashing stays in the background
restore worker, which independently verifies the fixed original and physical
guards. The small PID1 readiness check never reads 64 MiB. Optional evidence is
not a launch prerequisite. Launch state is consumed before fork and never reset,
including failed exec. All worker children receive fd3 closed. An admission flag
or missing SSH connection is not a retirement proof. Reset/stuck-I/O behavior
and physical watchdog timing remain outside these source guarantees.

## Verification and remaining work

Host tests execute actual C stream/hash/publication, real pipe EOF and process
termination, the fixed entry and shell init/handoff logic. Explicit adapters
cover identity, selected filesystem errors, mount/watchdog/network/worker bodies.
A public zero fixture goes through the real C receiver into the actual shell
handoff; no backup bytes or builder storage devices are used. Native qualification
passed on Pyrocene on 2026-10-31 from reviewed source `03dadc63`: 61 maintained
scenarios, two production refusals and four shell syntax checks, with explicit
ARM builder/`--max-jobs 0`. Output:
/nix/store/xy157pk0wz77k8izhj5q4w9gijsik0pz-shiba-ufs-image-receiver-1.
The 71,872-byte AArch64 receiver SHA256 is
cfbd2dfa8e605102055509a73868dc7e7aa6425a8008c57e369d6e80d9ea5e66.
All seven installed scripts match source. Evidence:
artifacts/ufs-image-receiver-20261031/native-package-2/. Both builds are terminal;
do not restart either consumed controller. This proves native userspace/model
qualification, not live PID1/watchdog/SSH, a boot image or physical UFS.

Output ufs-image-receiver includes the binary and fixed-layout
init/helper scripts, not BusyBox, Dropbear, crypto utilities, the storage workers,
their ELF closure, a kernel or a boot image.

Next: exact kernel profiles and reviewed canonical source pin, ccache-gated native
kernels, both packed/reviewed/frozen images, host packet and concrete restore-only
failure route. Stage81's final GrapheneOS B check remains pending; all its boot
and capture actions are consumed. Keep both jig cables attached. No new full 64 MiB
write approval exists, and no Android/OTA is allowed between the proposed phases.

The first native build also passed on source02ed929. Final source03dadc63 only
renames test fixture variables to task-specific names. The receiver binary and
all seven scripts are byte-identical across both successful native outputs.
