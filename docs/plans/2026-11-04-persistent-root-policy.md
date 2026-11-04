# Shiba persistent encrypted root support

Continue the 32 GiB GrapheneOS B / Linux A layout. The private GPT proposal has
35 occupied entries in a 128-entry declaration. Static inspection of the exact
factory bootloader supports that capacity; changed-layout boot and controlled
updates remain unqualified. This work grants no device operation or data reset.

The present Mobile profile uses a RAM LUKS file and a read-only UFS kernel.
The filesystem experiment admits only a 64 MiB boot_a fixture and finite I/O
budgets. A normal root needs ordinary buffered writes and journal flushes for
the lifetime of the boot. Reuse the proven USB, authenticated LUKS unlock,
mounted-generation checks and watchdog ownership.

## Kernel policy

Work in the Linux branch `shiba/persistent-root-policy`, based on bd42d6c.
Change `include/linux/soc/samsung/shiba-ufs.h`, `drivers/scsi/sd.c`,
`drivers/ufs/core/ufshcd.c` and `drivers/soc/samsung/Kconfig`.

Add an opt-in root mode mutually exclusive with the existing write experiments.
Start with every disk read-only and no root write grant. A privileged sd sysfs
request may grant root writes only on the exact handoff controller/LUN 0 with
4096-byte sectors and the actual kernel partition objects for 32 GiB userdata
and entry 35 named nixos-root. Check disk capacity, partition numbers, labels,
nonzero GPT identities and both exact intervals while retaining the open block
objects. The old 34-entry Android layout cannot satisfy this gate.

The grant lasts until reboot, including controller revalidation. Ordinary sd
write-protect detection still applies. Its LUN 0 presentation becomes writable;
the transport independently admits normal WRITE(10/16), optional FUA, only in
native LBA [10838528, 62436347). It allows ordinary all-zero whole-LUN cache
flushes before and after data, including sd's synchronous shutdown command.
Deny passthrough data writes, other LUNs/extents,
discard, erase and unlisted SCSI commands before DMA. There is no finite data or
flush budget in this mode. All read-only and fixture modes keep their behavior.

The gate protects the original Android-only layout against accidental early
use. It is not authentication against a malicious privileged kernel or root
process. Stage 1 must additionally verify both GPT copies, CRCs and the reviewed
layout invariants before requesting the grant. Kernel partition geometry alone
does not prove backup, Android userdata recreation or complete installation.

## Implementation and proof order

1. Add a failing host C-policy test for the missing root mode. Exercise actual
   header code under UBSan, including interval boundaries, payload overflow,
   CDB flags, unarmed/config-disabled state and lifetime I/O beyond fixture
   budgets. Implement the minimal command predicate.
2. Exercise the actual transport wrapper and sd presentation/grant functions
   with modeled kernel adapters. Check old-layout refusal, privilege, ownership,
   error cleanup, hardware write-protect and the pre-DMA call position. Implement
   the runtime gate and Kconfig exclusions. Run the existing affected policy
   controls. Review exact source before private integration.
3. Add stage 1 layout validation and a physical-LUKS profile. Keep actual GUIDs
   outside Git and Nix; use a digest of validated layout invariants for binding.
   Retain the working RAM profile. Validate the generated task graph and real
   payload, not only option evaluation.
4. Pin the reviewed Linux commit and add the matching root kernel profile.
   Before each Image realization, prove the exact native Pyrocene derivation
   uses CC and HOSTCC through persistent ccache. Build from clean integrated
   canonical source, with local ARM and emulation jobs disabled.
5. Prepare a reviewed installation/rollback procedure and exact artifact set.
   GPT writes must use native 4 KiB granularity, not the old 64 KiB restore path.
   Require affected-data backup and deliberate Android userdata recreation;
   no in-place encrypted F2FS shrink is qualified. Keep the original metadata
   and recovery route. Request artifact-scoped hardware approval only when
   these artifacts and the executable procedure are concrete.

Hardware acceptance remains: actual UFS-backed encrypted NixOS boot, writable
system operation and clean flush/read/cold persistence, USB/SSH/PTY, watchdog
ownership and GrapheneOS B recovery. Persistent boot A and boot-success/update
ownership follow their own qualification. Current component proofs and this
host implementation do not complete the installed-root goal.
