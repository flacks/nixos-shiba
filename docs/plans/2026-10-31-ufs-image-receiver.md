# Restore backup receiver and PID1 handoff

Implements the remaining receiver/handoff portion of
[filesystem qualification](2026-10-31-ufs-filesystem-qualification.md), using the
already reviewed restore and filesystem workers. This is source preparation;
stage81 recovery remains unverified and no new phone action is authorized.

The receiver transfers a private off-device original into the fresh restore
kernel's tmpfs. No backup enters Git or the Nix store. Existing authenticated
SSH and its UART-pinned ephemeral host key carry stdin. The helper itself does
not authenticate SSH or open a block device. It accepts no arguments and requires
the restore cohort/release/root and a private owned tmpfs directory.

## Fixed packet and publication

Agent implementation choice: a fixed 65-byte first-phase evidence line, then
exactly67,108,864 backup bytes, then EOF. A lowercase SHA256 plus LF supplies the
ciphertext digest. Sixty-four hyphens plus LF means missing evidence. Other
65-byte headers are malformed evidence; neither case may prevent restoration
of a complete original that matches the source-pinned hash. Truncated packets,
extra bytes or an incorrect original never publish readiness.

Use a one-use receive lease, exclusive/no-follow incoming files, streaming SHA256
and bounded memory. Only a complete hash-verified original becomes mode 0400
boot-a.original. Optional evidence may become ciphertext.sha256; its failure
must not suppress valid-original readiness. Publish the fixed mode 0400
SHIBA_UFS_IMAGE_RECEIVED_V1 LF marker last with no-replace atomic rename.
Before that publication, a failed/killed receiver cannot trigger the worker.
After it, lost SSH output is ambiguous and must never cause an automatic retry.

## Ordered implementation

1. tools/shiba-ufs-receive-core.{h,c}, tests/ufs-image-receive.c and its Python
   runner: actual private-file exact stream/hash tests first, then implementation.
   Extend through private tmpfs/owner/mode/one-use and atomic publication tests,
   with explicit filesystem-error adapters. No builder device, loop or DM.
2. tools/shiba-ufs-image-receive.c: fixed entry, fd3 closed, no caller paths,
   root/cohort/release/stdio gates and complete result. Test actual entry with
   adapted identity/path boundaries and real private RAM files.
3. tools/ufs-debug-runtime.sh and dedicated ufs-debug-init.sh/profile entry
   scripts: preserve qualified RAM scripts. PID1 creates a fresh bounded tmpfs
   before SSH, keeps watchdog ownership, starts the filesystem worker once or
   waits for valid receiver readiness and starts restore once. Set launch state
   before spawning; close fd3 in children. No restart or retirement claim from
   SSH loss, a deadline or a supervisor flag. Test actual shell flow with private
   metadata and explicit process/device adapters; retain existing USB setup.
4. Native-only ufs-image-receiver package: compile/link and run maintained
   private-RAM boundary checks on explicit Pyrocene SSH2222/`--max-jobs 0` after
   exact source review, canonical integration and private push. No kernel build.

The original restore worker rechecks source SHA and all physical guards before
its commands. Receiver acceptance proves RAM backup readiness only, not source
filesystem success, persistence, storage restoration or Android recovery.

All four source/package slices passed review and native Pyrocene qualification
on 2026-10-31 from source `03dadc63`. The 61 scenarios, two production refusals and
four shell syntax checks use the boundaries documented above. No new kernel,
packed image, live PID1/watchdog/SSH or physical UFS acceptance follows from them.

Next after this slice: exact FS/restore profile configs, canonical Linux pin,
native ccache-gated kernels, both packed/reviewed/frozen images and a concrete
restore-only failure route. Those and stage81 final B verification precede any
new full 64 MiB write approval. Keep both jig cables attached.
