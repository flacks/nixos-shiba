# Host packet for the bounded physical-filesystem experiment

Continue the paired-kernel/filesystem plan using the two completed images in
~/Sources/linux/pixel8-shiba/artifacts/ufs-paired-images-20261031/. Both archives
passed 24 isolated native checks each and independent artifact assessment. They
are frozen read-only host artifacts. This plan supplies no hardware permission.

## Known starting point and recovery contract

Stage72 retained one full64 MiB original plus a64 KiB prefix, after two agreeing
direct target reads. Two agreeing reads were previously confused with two full
retained files. A second full private host file is now created, separately
reopened/hashed and fsynced, in ~/.local/share/pixel8-shiba-backups/. Both full
files are0400 with distinct inodes on racecar's encrypted Btrfs home volume.
Neither original belongs in Git/store. Their exact paths and verification are
recorded in the paired-image artifact backup-preparation-1.json.

Both match1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478.
The target remains LUN0 boot_a: start5121227824,size512131072,4096-byte native
blocks[153478,169862). Every other partition and modem/NV/eUICC is outside scope.

The filesystem image starts its worker automatically. Its own before-hash gate
prevents formatting a changed original, but a lost connection before the final
result cannot distinguish that refusal from a write that began. Therefore the
host sequence first RAM-boots the existing restore image without uploading any
ready/original asset. Normal disks stay RO and PID1 waits. Read/hash exactly
the full64 MiB, validate geometry/cohort, and require the known original before
admitting the filesystem boot. A mismatch stops before the experiment.

No Android/OTA may run from that verified gate until original restoration. Each
transition goes through owner-assisted physical Fastboot, with firmware reset
retiring the previous kernel. An unexpected stock boot or cohort stops/reassesses
the old packet. Known original plus this closed interval makes restore-only
recovery safe after lost filesystem telemetry. The two artifacts are reused;
there are three normal RAM boots: RO preimage gate, filesystem, original restore.

Prepare one firmware fallback rather than repeating the Linux restore worker.
After a physical reset, a fully qualified bootloader may flash the full verified
original only to boot_a once. This recovery does not depend on Linux networking.
Require the exact non-01234 Shiba binding, unlocked bootloader (not fastbootd),
active B, has-slot:boot=yes, partition-size:boot_a=64 MiB and a download ceiling
of at least64 MiB before the experiment. Pass the verified sealed original by
an inherited FD, with no slot, verification, erase, format or other flash option.
The full-sized image also avoids host-side AVB footer relocation in AOSP
fastboot's copy_avb_footer path. This is a proposed recovery mechanism, not
hardware qualification or permission; its frozen host adapter still needs review.

One fourth, failure-only RAM boot reuses the restore image without uploading
anything, solely to read/hash the original after firmware fallback. Thus the
packet proposes three normal boots, at most four RAM boots total, one original
upload/worker attempt and at most one bootloader flash of the same64 MiB extent.
A firmware ACK alone is not restoration/readback proof. Missing or disagreeing
independent readback stops qualification and requires reassessment. No automatic
repeated upload, writer or flash. The earlier restore-only retry reserve is
replaced by this path; none of these proposed new device actions is authorized.

Primary source for the host footer behavior:
https://android.googlesource.com/platform/system/core/+/d441d52540a4e8edd0fa33d8c6a7c43ce609bd8f/fastboot/fastboot.cpp

## Implementation slices

1. Add tools/shiba_ufs_filesystem_host.py plus focused tests. Strictly parse the
   real filesystem result/checkpoint and restore transaction schemas, including
   typed booleans versus integers, malformed/extra/duplicate fields and bounded
   bytes. Distinguish physical original restoration from the full persistence
   milestone. Missing/mismatched optional ciphertext evidence cannot suppress a
   valid-original restore. Test actual worker-shaped success and failure data.
2. Add reusable exact-size streaming/header helpers and private-backup FD checks.
   Reuse tools/shiba_ufs_backup.py owned-process timeout handling and the existing
   UART-key/SSH identity primitives; inspect real callers first. No backup bytes
   in source/store. Test the65-byte header+exact64 MiB body+EOF boundary with
   private regular-file/pipes and explicit adapters, never network/devices.
3. Implement a durable, single-consumption host phase ledger, separate from
   observed outcomes. Persist attempted entry/boot/upload before submission.
   A command timeout or lost SSH result does not authorize resubmission. A
   result file does not prove worker retirement; use bound cohort/PID/start-time
   and child/process observations, or the approved firmware reset boundary.
4. Prepare artifact-local frozen runners for the exact two Image hashes, both
   original FDs, UART source, unique non-01234 Pixel serial, active B/unlocked
   bootloader and bounded temporary RNDIS interface. Only the packet's approved
   next phase can submit a command. Existing OnePlus endpoints remain untouched.
   No getvar-all, account/SIM/modem probes, slot changes or other partition writes.
5. Integrate/private-push reviewed source before generating a reviewable packet.
   Test the complete host state/transport boundary with explicit adapters and
   negative controls for changed image/backup, stale key/cohort, late/missing
   observations, writer ambiguity and recovery-only paths. Existing qualified
   kernel/worker/compact outputs must remain unchanged; no kernel rebuild is
   needed for host-only code.
6. Verify stage81 GrapheneOS B using only its covered final read-only verifier.
   The owner return question is already pending; do not repeat it. Prepare the
   full packet and independent frozen-runner review before asking for fresh
   whole64 MiB authorization. Include three normal boots, the failure-only
   bootloader original restore and fourth read-only RAM boot, actual limits and
   physical recovery cues.

## Runtime evidence and limits

Use fresh UART-pinned SSH identity per boot and exact USB serial/MAC/release.
Collect filesystem result, checked flush/direct ciphertext checkpoint and actual
worker retirement; reset into the restore profile, upload known original once,
and verify independent raw before/after hashes plus original restoration.
Restoration remains necessary even if the filesystem transaction or optional
persistence check failed. The original receiver readiness marker follows EOF
and hash verification; a lost upload response is ambiguous and is never retried.

Finish with full original readback and GrapheneOS B health, keeping both jig
cables attached. Preserve unchanged900s PID1 watchdog feeding and the actual
unqualified physical reset-timing limit. Reboot persistence is not power-loss
durability; allocation, production unlock/KDF and Mobile stage2 remain later.
