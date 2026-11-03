# Shiba UFS bring-up

Goal: UFS reads and bounded writes, then an encrypted Mobile NixOS root.

[Stage 90](ufs-persistence-stage-90.md) passed the bounded 64 MiB encrypted
filesystem transaction, fresh-kernel read-only reopen, original restoration,
independent full readback and GrapheneOS B return. RNDIS, authenticated SSH/PTY,
all six host network cleanups and UART closure passed. Stage 88 separately
qualified an encrypted Mobile NixOS RAM root. Persistent root allocation and
installation remain next; power-loss durability and UFS suspend/resume are
unqualified. The earlier read-path design below describes the initial candidate.

Stage 71 qualified a HS-G4 two-lane link, four 4096-byte-block LUNs,
all 62 Android partition associations and two matching direct 64 KiB reads.
RNDIS, authenticated SSH and PTY passed; GrapheneOS B returned unchanged.
See [the read-only hardware result](ufs-read-only-stage71.md).
[Stage 72](ufs-boot-a-backup-stage72.md) saved and independently verified all
64 MiB of inactive `boot_a` off-device before
a separately approved bounded write/flush/read/restore test.

## Read path and inherited firmware state

The candidate adds the Tensor G4 host/PHY calibration used by the Husky port.
Its source is pinned at
[linux-omarchy-mobile 289221a8](https://github.com/derekross/linux-omarchy-mobile/tree/289221a8e1f1d496f9c90b0d39d10caab8588268).
The [Husky UFS report](https://github.com/derekross/omarchy-mobile/blob/6362a695215989de316542c227c8b606a6fbf1ad/device/husky/UFS-PLAN.md)
records a working HS-G4 two-lane link and persistent root. That reference guided
the initial read path; Shiba's own hardware results are linked above.

The saved Shiba DT agrees on HCI13200000, vendor13201100, UniPro13280000,
UFSP132a0000, PHY13204000, SPI466, SYSREG13020000/710, PMU3ec0 bit0,
reset gph5-1, refclock gph5-0 and VCC gpp0-1. The RAM DT adapter preserves
the signed four-DTB bundle and ABL overlays, disables the stock host, and
creates a generic host/PHY using the existing pins and VCC supply. Clock
providers declare nominal178/267/38.4MHz inherited rates. This does not
qualify CMU ownership, suspend or full power management.

For the first boot, every sd disk is presented read-only, including on
revalidation. A separate SCSI command allowlist blocks writes, discard,
erase, flush and other unlisted commands before DMA, including SG_IO via a
disk whose software RO flag was cleared. SG, BSG and inline crypto stay
disabled. UFS initialization still changes link/device state through query
operations; this policy protects block data, not every UFS attribute.

The RAM init retains stage68 networking/SSH. A bounded background task lists
LUN/partition names, start/size in512-byte sectors and RO flags, then makes
two direct64KiB reads of the64MiB `boot_b` partition into RAM and compares
them. It refuses reads if any enumerated disk/partition is writable, fewer
than four LUNs appear or boot geometry differs. No partition is mounted.
The inherited watchdog reload window is600seconds for this candidate,
with the original60-second default preserved in Kconfig. Only WTCNT is fed;
the watchdog remains active after the cutoff. The cutoff is not a reset
timestamp, and stock recovery can require several reboots.

Pass criteria: the exact image boots, stage68 USB/SSH remains usable, UFS
reaches a link, all four LUNs and the expected partition geometry appear
read-only, both direct reads agree, and GrapheneOS B returns unchanged.
Retain UART, dmesg and the complete geometry. A link/probe failure is useful
evidence and is not storage acceptance. Keep the jig attached throughout.

## First bounded write

After the read-only result, select and back up an exact test extent before
building a write-enabled image. An inactive boot partition may provide a
small recoverable test area without repartitioning userdata; its actual
slot, contents and rollback path must be established first. Do not assume
unallocated-looking sectors or an Android filesystem's free blocks are safe.

The write candidate must constrain CDB type, LUN, LBA range and transfer
length; deny other storage commands; write a known pattern; flush through
the reviewed path; verify it with direct reads; restore the saved bytes;
and verify restoration. Preserve the original off-device backup. This needs
its own concrete artifact/range approval. No GPT or userdata layout change
belongs in the first R/W test.

[Stage73](ufs-prefix-stage73.md) implements the opt-in bounded command policy,
single local write/restore worker, fresh full-backup gates and delayed SSH.
Its native/software checks do not yet qualify a phone write.

The bounded LUKS2/ext4 and encrypted Mobile RAM-root milestones are now proven.
Repeated I/O and error recovery beyond this fixture, persistent root geometry,
and the Android 16/32 GiB userdata/Linux split remain to design and qualify.
Production passphrase/KDF policy remains separate; the OnePlus Qualcomm
key-release backend is not a Pixel implementation.
