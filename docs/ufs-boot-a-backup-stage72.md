# Stage72: read-only full boot_a backup

[Stage71](ufs-read-only-stage71.md) qualified UFS reads and RNDIS/SSH.
This run reuses its exact RAM image: 19,972,096 bytes, SHA256
`fc3a2100cc67869b0f2c9ea0317e636c5c8cbc6d479396ea48ce7b8f4111929f`.
Its payload still reports trial71 and release `7.3.0-rc7-shiba-ufsro3`;
stage72 identifies this separate backup operation, not a new kernel.
Production kernel and Mobile NixOS configuration are unchanged.

The inherited init makes its two direct 64 KiB `boot_b` reads. After the
standard UART-pinned RNDIS/SSH/PTY proof, a fixed script rechecks all disks
read-only, four LUNs, 62 partitions and a unique `boot_a`. It requires the
measured LUN0 geometry (start512 1,227,824, size512 131,072; native blocks
4096/4096), exact replacement OF controller and driver, and matching devt.
It compares two direct full 64 MiB reads in RAM, then transfers one RAM
copy to racecar. No block-device output, RO ioctl or filesystem mount occurs.

The host verifies exact length, both-read digest and an unchanged RAM-source
hash. It saves the full partition and its original 64 KiB prefix as mode400
files, fsyncs their data and directory, and independently reopens/hashes both.
The backup begins only with at least80 seconds left in the120-second host
window; preparation, transfer and confirmation have bounded timeouts.
One-use reservations prohibit retries and repeat preparation. Each local command
owns a separate process group; a timeout kills and waits for that group,
including the SSH child, before cleanup. An actual RTK descendant-process
regression reproduced the original timeout leak and passes after the fix. Interface
identity and cleanup retain stage71's alias-rename protection.

A backup metadata file alone is not acceptance. Late timeout or metadata
fsync failure can preserve useful copies while the trial fails. The
`host-traffic-result.json` accepted result, exact backup bytes/digests and
fresh target binding must all be checked before any future write candidate.
A future write gate must re-read and revalidate the durable copies; this
backup does not grant permission to write.

Software checks cover the actual shell on disposable files and exact packed
ARM BusyBox on native Pyrocene, receiver durability/failure boundaries and
the actual host-main backup/cleanup integration. Sysfs/block type/SSH are
modeled in those checks. Hardware backup acceptance remains pending a fresh
owner-approved RAM boot. Keep both jig cables attached; return by physical
Fastboot/Start, then verify GrapheneOS B. No slot/GPT/userdata/firmware/modem/
eUICC change belongs in this run.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-backup-72/`.
After backup, prepare a separate default-off, pre-DMA LUN/LBA-bounded write
candidate for native interval `[153478,153494)`, with a deterministic64KiB
pattern, explicit checked whole-LUN flush, direct readback, restore and full
partition hash. Its own artifact/range approval is required. Direct readback
will not establish power-loss durability.
