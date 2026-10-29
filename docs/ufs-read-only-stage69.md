# Stage69: SSH passed; UFS children were not populated

The UFS goal is read/write. Stage69 qualifies the read path first, using
the working RAM SSH setup. One approved RAM boot ran successfully. RNDIS/SSH/PTY passed, but UFS
reported zero disks and failed before either direct read. No storage payload
was written. GrapheneOS B return was verified over ADB at
2026-10-29T01:15:41Z (October 28 locally), with boot complete and the expected
GrapheneOS build, bootloader and radio unchanged.

- Kernel source: `7d55aedd32dc66631d3eeb97e61a0461d7b0653f` in private
  `jean/linux-shiba`, branch `shiba/bringup`.
- Packed userspace source: `f6a0392683f520de64263a31b2d35328a5a04156` in
  private `jean/nixos-shiba`.
- Release: `7.3.0-rc7-shiba-ufsro1`.
- Image: `mainline-ufs-read-only-69/image-v1/boot-mainline.img`,
  19,972,096 bytes, SHA256
  `a1924088f42ce9643990ff666d08a61b19b2b900d17492fbf19a81e5e8824e5c`.
- Kernel Image SHA256:
  `587cbd931532fec5c70c27bfbb1026b81b95fb7c406ba1912de20e844b798c9c`.

Native Pyrocene build passed with persistent `/var/cache/ccache` and local
jobs disabled. All 107 requested settings survived normalization; seven
changed C objects carry aarch64, warnings-as-errors and ccache evidence.
Thirteen native checks passed on the actual packed ARM userspace, including
SSH authentication/PTY and the direct 64 KiB dd/stat/cmp commands on RAM
files. All five packed shell scripts pass native syntax checks. This does
not prove the Shiba kernel, UFS link or DMA behavior.

The compressed initramfs is 14,828,689 bytes, leaving 899,951 bytes before
the existing DTB load address. Kernel and initramfs load ranges fit. The
signed four-DTB bundle is unchanged; the actual adapter also passes the
host OF model with all four stock property sets, explicitly modeling ABL
root identity and the already qualified USB PMU fixup.

The first native attempt stopped at config validation: `SCSI_BSG` was an
obsolete request, and the hidden UFS crypto option was omitted by Kconfig.
The profile now disables the real `BLK_DEV_BSG` and its crypto parent,
`BLK_INLINE_ENCRYPTION`; post-build validation still rejects active UFS
crypto. The general config validator is unchanged. The failed attempt is
preserved under `build-attempt-1/`. A userspace harness invocation also
stopped before execution because Python was absent from the builder PATH;
using its pinned ARM interpreter resolved that. No phone action occurred.

Current Android metadata still reports 62 named partitions, with boot_a on
sda13 and boot_b on sda23. This supplies an independent name-map check for
the coming UART inventory. UART framing alone cannot prove every partition
record arrived; compare its records with this map and the SSH inventory.
Actual native sector geometry remains a hardware result to collect.

The candidate presents every sd disk read-only and filters SCSI commands
before DMA. It lists storage metadata and makes two direct 64 KiB reads of
the uniquely selected 64 MiB boot_b into RAM, comparing them without a
mount. UFS link/device initialization still changes device state. The
bounded inherited-watchdog feed window is ten minutes; keep the jig attached
through recovery, which can include several stock reboots.

The actual OF notification path explains the missing devices. The UFS core
initcall ran after `driver_init` registered the OF notifier. Applying the
changeset created the parent bus with `OF_POPULATED`; child notifications
skipped its unset `OF_POPULATED_BUS`, and later normal population stopped
at the existing parent. The working USB adapter runs in the early phase.
An actual-C regression reproduces zero children for late attachment and
five for early attachment.

A second prerequisite was absent: `PINCTRL_ZUMA=n` excluded the exact stock
`google,zuma-pinctrl` match. Live diagnostics show the fixed VCC regulator
waiting for its GPIO supplier. Stage70 moves UFS to early init after USB,
requires Zuma pinctrl in Kconfig, and enables the existing driver. This does
not yet prove GPIO, regulator, PHY or link operation.

The capture closed at boot+900 seconds: 1,355,674 bytes, zero serial writes,
no collector errors. Mainline emitted 118 watchdog feeds, stopped feeding
at 600,576 ms, and sent heartbeats through uptime678.62s. One stock6.1 kernel
banner appears later. This is stock boot evidence, not a verified Android
slot/build or an exact reset count. The cause of prior kernel-panic boot
reasons remains unproven.

ADB return verification reported `watchdog,apc,early` / `watchdog` boot reasons.
This verifies the returned Android state; it does not establish an exact
recovery reset count or the cause of earlier panic reports.

Next: run the separately approved [corrected stage70 image](ufs-read-only-stage70.md).
Collect UFS read proof, geometry and kernel logs. Then select an exact backed-up
test extent and qualify a write/read/restore cycle with LUN/LBA bounds.
No GPT, userdata layout, slot, firmware or encryption operation is part of
stage69. See [the UFS bring-up sequence](ufs-bringup.md).

Artifacts are under
`~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-read-only-69/`.
The production flake pin, kernel recipe/config/lock and exact bootstrap
derivation remain unchanged at
`/nix/store/xnhzp9gp4jdmwrj6p6ll2pdl8ra76jmq-pixel8-kernel-bootstrap-7.3-rc7.drv`.
