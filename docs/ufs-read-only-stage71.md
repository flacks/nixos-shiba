# Stage71: UFS reads and RNDIS/SSH qualified

Stage70 confirmed pinctrl and fixed VCC binding, but its three fixed clocks
collided on the cached dynamic-node name `<NULL>`. This candidate adds
explicit `shiba-ufs-nominal-{unipro,core,ref}` names. Rates, phandles, consumers,
read-only policy and early-init order are unchanged.

Kernel: `ccb83bec297e387045e406aa5ef9bd1aacaa1e10`, private `jean/linux-shiba`.
Packed userspace: `cbd4c841eebcbde434eb0752a0c7f72ad6644f28`, private
`jean/nixos-shiba`. The actual adapter/OF attach/fixed-clock setup regression
fails with the old source and passes after the fix, including the existing
construction/allocation/topology controls. CCF registration remains modeled;
the hardware result below now qualifies link and reads. Full clock and power-management ownership remains unqualified.

Native Pyrocene build passed in605.87s with persistent ccache and local jobs0.
All107 settings,16 source bindings,10 ARM relocatable objects and the actual
linked USB<UFS<level0 order pass. Fourteen checks on the packed ARM userspace
pass, including trial71 selection, timeout, direct-read tools on RAM files,
SSH authentication/PTY and rejection controls; namespace cleanup exited0.
Independent source, image and runtime reviews found no blocking issue.

- Release: `7.3.0-rc7-shiba-ufsro3`.
- Image:19,972,096 bytes, SHA256
  `fc3a2100cc67869b0f2c9ea0317e636c5c8cbc6d479396ea48ce7b8f4111929f`.
- Frozen plan SHA256:
  `c60ee3a251113fbe699ca64ef54ffe51a87261d1cfdd81b9f86cb0fc34de35ef`.

The host helper follows interface alias renames only when the same ifindex,
USB path, MAC and USB serial remain. Actual-main controls cover renames,
replacement rejection and cleanup after an applied timeout. Diagnostics now
select by OF path and print modaliases so the replacement host and PHY are
identifiable. The old filter did not prove either device was missing.

The owner-approved image booted once on 2026-10-29. UFS reached
`FAST series_B G_4 L_2`: HS-G4, two lanes. All four LUNs appeared with
4096-byte logical and physical blocks. All 62 partition names and device
associations match the saved Android map; UART and SSH agree on the size
of all 66 disk/partition nodes. Every node remained read-only. The replacement
`exynos-ufshc` host, `samsung-ufs-phy`, three fixed clocks, pinctrl and VCC bind.

Exactly two direct 65,536-byte reads from `boot_b` agreed, SHA256
`cb1765804524c15479e1a3e88447d1d30ba8fba56154a5c6ee38bde105a2723d`.
RNDIS passed three ICMP exchanges, the exact HTTP proof, three authenticated
SSH proofs, diagnostics and live PTY. The host helper followed the alias
rename at unchanged ifindex 293 and USB path. Temporary address cleanup
succeeded and an independent readback confirmed its absence.

GrapheneOS B returned and was verified at **14:52:20 UTC**, boot complete,
with the expected build, bootloader and radio unchanged. The one-entry,
one-boot approval is consumed. UART saved 344,928 bytes with zero serial
writes or recorded reader errors. The reader reached EOF after 622.66 seconds;
its final counter query returned EIO. The capture therefore does not establish
the complete recovery sequence or reset count. Keep both jig cables attached.

The next read-only run will back up all 64 MiB of inactive `boot_a` before a
write-enabled image is built. Its observed LUN0 start is 1,227,824 sectors of
512 bytes; the proposed first 64 KiB is native 4096-byte LBA interval
`[153478, 153494)`. No backup or data-write approval exists yet.

UFS reports write cache disabled and read cache enabled. `fsync()` success
can occur without a device flush; a future flush test must issue and check
an explicit command, whose scope is the whole LUN. Direct readback does not
prove power-loss durability. Encrypted Mobile NixOS follows bounded write,
restore and error-recovery proof. Production pin/recipe/config/lock and the
bootstrap derivation remain unchanged.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-read-only-71/`.
