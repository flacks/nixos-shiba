# Stage71: distinct UFS clock names

Stage70's missing pinctrl/OF prerequisites are resolved, but its three fixed
clocks collided on the cached dynamic-node name `<NULL>`. This candidate adds
explicit `shiba-ufs-nominal-{unipro,core,ref}` names. Rates, phandles, consumers,
read-only policy and early-init order are unchanged.

Kernel commit: `ccb83bec297e387045e406aa5ef9bd1aacaa1e10`, private
`jean/linux-shiba`. The actual adapter/OF attach/fixed-clock setup regression
fails with the old source and passes after the fix, including the existing
construction/allocation/topology controls. It models CCF registration and
does not prove hardware clock or UFS behavior.

The native Pyrocene build passed in 605.87 seconds with persistent ccache
and local jobs disabled. All107 settings,16 source bindings,10 ARM objects
and actual linked USB<UFS<level0 order pass. Release:7.3.0-rc7-shiba-ufsro3.
Runtime selection uses trial71 with an actual-shell regression. The host helper follows interface alias renames only when the
same ifindex, USB path, MAC and USB serial remain. Diagnostics select by OF
path and print modaliases so the replacement host and PHY are identifiable.
Focused model tests and independent incremental source review pass.

No stage71 image or boot approval yet. Next is native build/image/userspace
qualification, then one separately approved RAM trial for four LUNs/native
geometry and two matching direct 64 KiB boot_b reads. No write extent has
been selected or approved. Encrypted Mobile NixOS follows real UFS R/W proof.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-read-only-71/`.
