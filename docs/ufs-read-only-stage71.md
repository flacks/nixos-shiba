# Stage71: distinct UFS clock names, ready for a hardware trial

Stage70 confirmed pinctrl and fixed VCC binding, but its three fixed clocks
collided on the cached dynamic-node name `<NULL>`. This candidate adds
explicit `shiba-ufs-nominal-{unipro,core,ref}` names. Rates, phandles, consumers,
read-only policy and early-init order are unchanged.

Kernel: `ccb83bec297e387045e406aa5ef9bd1aacaa1e10`, private `jean/linux-shiba`.
Packed userspace: `cbd4c841eebcbde434eb0752a0c7f72ad6644f28`, private
`jean/nixos-shiba`. The actual adapter/OF attach/fixed-clock setup regression
fails with the old source and passes after the fix, including the existing
construction/allocation/topology controls. CCF registration remains modeled;
this does not prove hardware clock or UFS operation.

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

Stage71 has not booted; fresh owner approval is required. The proposed trial
is one RAM boot with normal UFS initialization, four-LUN/native-geometry
inventory, two matching direct64KiB boot_b reads into RAM and the temporary
RNDIS/SSH test. Keep the jig attached. After evidence, owner physical
Fastboot/Start can return promptly;600s feed/900s capture remain the fallback.
No write extent has been selected or approved. Encrypted Mobile NixOS
follows real UFS R/W proof. Production kernel pin/recipe/config/lock and the
bootstrap derivation remain unchanged.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-read-only-71/`.
