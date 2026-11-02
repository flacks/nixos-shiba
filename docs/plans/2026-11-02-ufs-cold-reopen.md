# UFS/RNDIS/SSH completion audit and cold reopen

The active objective remains “UFS/RNDIS/SSH fully work”. Stage82 v4 is useful
hardware evidence, not proof of every remaining integration boundary. Its
immutable packet is under `artifacts/mainline-ufs-filesystem-82-v4` in the
Pixel workspace. All its device scopes are consumed and GrapheneOS B is back.
The preceding goal turn made progress: physical persistence/recovery, maintained
host corrections and documentation were completed. This resumed turn has no
running device job to wait for and must prepare the next missing proof.

| Requirement | Current authoritative evidence | Remaining verification |
|---|---|---|
| Native mainline boot and storage identity | Stage71 inventory and stage82 frozen profiles/cohorts | Recheck in the next approved trial |
| UFS ordinary encrypted filesystem I/O | Stage82 LUKS2/ext4 transaction and checked flush | Fresh-kernel unlock/fsck/mount/content check |
| Data survives a kernel transition | Stage82 complete ciphertext digest matches | Verify persisted bytes through DM/ext4 |
| Original recovery | Linux CDB report, firmware fallback and independent full original readback | Exercise corrected maintained host path through Linux readback |
| RNDIS and authenticated SSH | Stage82 four boot cohorts/five clean leases; prior sustained/PTY trials | Carry encrypted-storage checks and a fresh PTY check in the next trial |
| Repeatable development use | Reviewed source and qualified images; diagnostic PID1 watchdog | Development watchdog lifetime and later Mobile stage1 handoff remain open |

## Approach

Extend the existing bounded arrangement with a read-only reopen command in the
restore image, before uploading the original. It uses the same fixed `boot_a`
geometry, public disposable fixture key and payload. The normal block devices
remain read-only; the new mapper must be read-only and have exactly the expected
slave. Mount ext4 with `ro,noload,nodev,nosuid,noexec`, compare the fixed payload,
unmount and close the mapper. Compare complete ciphertext before and after.
The existing restore preflight must pass again after all holders are gone.

This choice reuses the qualified restore kernel and compact binaries. A separate
fourth verifier boot would consume the existing rescue allowance before recovery.
Skipping reopen would preserve the current evidence gap. Repartitioning userdata
or integrating a full Mobile root now would combine unrelated boundaries.

The verifier accepts no target, password or command argument. An expected
checkpoint is data restricted to one canonical SHA256 value; it must match the
preceding successful filesystem result. Its one-use claim, private RAM scratch,
fixed paths, foreground children and cleanup report are independently checked.
No formatter, filesystem repair, discard, write-capable mount or mapper is used.
Failure must not hide the obligation to restore the known original. Uncertain
cleanup requires a firmware reset/recovery, not a second verifier or writer.

## Ordered work

1. Real-shell transaction regression and read-only DM/mount metadata policy.
2. Fixed device adapter, full digest checks, one-use worker and retirement/result
   contract; model adverse boundaries and execute safe native ARM checks.
3. Add only shell payload to the qualified archive, preserving kernel, DTB,
   binaries, SSH keys, utility prefix and image load/header parameters.
4. Extend the maintained one-use host workflow with optional reopen evidence,
   authenticated cohort and explicit cleanup/retirement before original upload.
   Preserve restore/fallback despite missing optional success telemetry. Include
   a fresh read-only SSH PTY check.
5. Independently review source, final image bytes and a fresh concrete packet.
   Request exact hardware approval only when these are reviewable. No old packet
   runtime, consumed admission or old approval is reused.

Host preparation is covered by the continuing development request. New phone
boots/writes are not authorized by this document. Keep the existing finite
watchdog/feed policy and hardware admission bounds for this next storage test;
do not silently convert the diagnostic image into a production system.

## Completion remains unproven

The next trial must show a fresh kernel opening LUKS, a read-only mapper and ext4
mount, correct file bytes, cleanup, unchanged ciphertext, known-original restore
and full independent readback, RNDIS/SSH/PTY and GrapheneOS B return. Host/model
checks cannot satisfy these hardware requirements. This slice does not settle
root allocation, OTA ownership, production unlock/KDF, watchdog lifetime, or a
full Mobile NixOS stage1/stage2 boot; the encrypted-root reuse map tracks those
remaining parts of the project.
