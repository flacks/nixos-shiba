# Shiba UFS bring-up

Goal: UFS reads and bounded writes, then an encrypted Mobile NixOS root.
The working baseline is stage68: RAM boot, RNDIS, authenticated SSH and PTY,
followed by a verified return to GrapheneOS B. Stage69 booted with that RAM setup but found zero disks: its dynamic OF
parent bus was created before normal population and its children were
skipped. Its profile also omitted the exact Zuma GPIO provider.
[Stage70](ufs-read-only-stage70.md) corrects both prerequisites; UFS read/write
hardware acceptance is still pending.

## First reads: stage69 result and stage70 correction

The candidate adds the Tensor G4 host/PHY calibration used by the Husky port.
Its source is pinned at
[linux-omarchy-mobile 289221a8](https://github.com/derekross/linux-omarchy-mobile/tree/289221a8e1f1d496f9c90b0d39d10caab8588268).
The [Husky UFS report](https://github.com/derekross/omarchy-mobile/blob/6362a695215989de316542c227c8b606a6fbf1ad/device/husky/UFS-PLAN.md)
records a working HS-G4 two-lane link and persistent root. That is reference
evidence; Shiba still needs its own result.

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

Then qualify repeated I/O and error recovery, native block geometry and the
Android16/32GiB userdata/Linux split. Only afterward prepare LUKS2/ext4 and
Mobile NixOS stage1/stage2. Headless passphrase unlock needs its own work;
the OnePlus Qualcomm key-release backend is not a Pixel implementation.
