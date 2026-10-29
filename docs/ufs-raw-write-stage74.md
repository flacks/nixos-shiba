# Stage74: raw UFS write/flush/restore qualified

The 2026-10-29 phone trial passed one bounded raw transaction on boot_a's first
64 KiB, native4096 LUN0 interval [153478,153494). All seven ordered SG_IO
commands returned zero transport/SCSI/status/residual/sense fields. Pattern
readback, original restoration and the full64MiB before/after hash matched.
Kernel logs show exactly two WRITE16 and two whole-LUN SYNC10 admissions,
without redispatch. UART and pinned authenticated SSH receipts agree.

RNDIS/HTTP, three SSH commands and PTY passed. Four LUNs/62 partitions match
Android and the inherited two64KiB boot_b reads pass. GrapheneOS B returned
through owner physical Fastboot/Start and was verified19:21:33Z with unchanged
build/firmware. Host address and owned UART reader are gone. The final serial
capture ended with EOF/counter EIO after the accepted transaction; ADB proves
the B return separately.

The earlier73 boot aborted before the writer because its no-swap kernel omitted
/proc/swaps. Fix3f39b45117df now validates the running kernel config and its
absent/empty table. Stage74 changed only that preflight archive entry; the raw
kernel, producer, DTBs, keys and original prefix stayed identical. Native19
checks and independent source/image/runtime/frozen/hardware reviews passed.

Candidate20,033,536B SHA256
`807c48b9277619fe7882ebaa0e3b9905f02a62e9b15b7b9f5b93a23a2d6555a1`;
original full boot_a SHA256
`1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478`.
Exact accepted UART prefix303377B SHA256
`47a820a7ba8b2e72a0b655940595001efe69b1365341f6513374f7d41d831469`.
The external74 attempt deliberately reused runtime cohort73. Its separate
approval/entry/RAM boot are consumed; never replay them.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-bounded-write-74/`:
`host-traffic-result.json`, `ufs-prefix-result.json`, the private accepted UART
snapshot, `hardware-write-review-v1.json`, cleanup readback, `android-final.json`
and `trial-final-assessment.json`. Preserve the0400 full/prefix72 backups.

This qualifies the tested raw data path, not ordinary writable block devices,
filesystem behavior, fault recovery, power-loss durability or encrypted NixOS.
The next boundary is the separately guarded normal-block profile/producer with
synchronous O_DIRECT writes, fdatasync and explicit checked SCSI flushes; keep
the already-reviewed policy branches and master swap repair when integrating.
Sustained watchdog ownership and filesystem/crypto/boot packaging still follow.
