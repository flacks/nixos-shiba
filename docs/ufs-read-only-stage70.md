# Stage70: pinctrl/VCC bind; UFS fixed-clock names collide

Stage69 proved RAM SSH still works, but UFS found zero disks. The
[stage69 record](ufs-read-only-stage69.md) traces this to OF population
ordering and a missing Zuma pinctrl prerequisite. Stage70 fixes those
concrete defects. One approved RAM boot reached init and authenticated SSH
diagnostics, but UFS again found zero disks; neither direct read ran.

- Kernel source: `8a1e20dcad48a3efaef714d00c9ecc2032e1585c`, private
  `jean/linux-shiba`, branch `shiba/bringup`.
- Packed userspace: `d9c9fd3ae351937711e2b82778948d94355932af`, private
  `jean/nixos-shiba`.
- Release: `7.3.0-rc7-shiba-ufsro2`.
- Image: `19,972,096` bytes, SHA256
  `351a6c14287fdf70339ab08fd54ac423746388dd312e36f4c227c9822055df17`.
- Kernel Image SHA256:
  `2404baec7a4e099848638ee44a8485a8145c03973cf757ecda1dabfdee0830be`.

The adapter now runs in the early phase after USB. The actual linked
System.map confirms USB < UFS < level0, before driver_init. The UFS Kconfig
option requires PINCTRL_ZUMA; the native normalized configuration enables
it. No pinctrl driver logic changed. The existing table audit passes all
56 banks, 13 aliases and 176 stock groups, with its two previously known
invalid stock groups unchanged. That audit is not GPIO hardware proof.

The native Pyrocene build passed with persistent ccache and local jobs0.
All107 requested settings,16 source hashes and10 aarch64 objects are bound
to the output. Independent review checked exact compiler/source/-Werror
arguments and ELF relocatable objects. Fourteen checks passed on the actual
packed ARM userspace, including trial70 selection, timeout, direct RAM-file
read tools, SSH authentication and live PTY. The signed four-DTB bundle is
unchanged and load ranges fit. Independent source/image review found no
remaining issue. These results qualify the candidate, not Shiba UFS.

The first stage70 build was explicitly cancelled before completion when
its copied profile still disabled Zuma. Inputs, logs and cancellation are
preserved in build-attempt-1; the successful corrected derivation is
`/nix/store/87v9ib30zm2grp7s95i3s54jbav9azpg-shiba-ufs-read-only-kernel-7.3-rc7.drv`. The source-order regression records the original failure and
corrected five-child result. A separate actual-shell test caught a trial
marker mismatch before packing; the shared init now selects shiba-ufs70
and starts its UFS worker consistently.

The storage policy is unchanged: all sd devices read-only plus a command
allowlist before DMA; four-LUN/partition inventory; two direct64KiB boot_b
reads into RAM and comparison. No mount or LBA write. The SSH diagnostics
also record filtered kernel logs and UFS/pinctrl/regulator driver/supplier
state, so the next probe failure has useful binding evidence. Required
command failures remain terminal; six actual-shell controls cover that.

The final plan SHA256 is
`4bed9269646edfeb56d653b17ae79bccd406845392e867c8bb08d4517082719e`;
its one entry and RAM boot are consumed. The entry command timed out, but
Fastboot/UART proved delivery without repeating it.

Live pinctrl controllers and the fixed VCC regulator now bind. The reference
clock binds, while core and UniPro clocks fail with `-EEXIST`. Dynamic OF
attachment gives each node the cached name `<NULL>`; without explicit
`clock-output-names`, all three request that CCF name. The minimal fix in
kernel `ccb83bec297e387045e406aa5ef9bd1aacaa1e10` gives them distinct names,
preserving rates and wiring. Actual OF attach and fixed-clock setup reproduce
the collision; the corrected adapter passes with three providers under UBSan.
Independent review found no blocking issue. This still needs a new hardware trial.

The standard host test stopped before any mutation when udev renamed `usb0`.
One later UART-key-pinned SSH diagnostic on the same ifindex/USB path passed
at boot+116.17–116.55s, inside the 120s window. Its temporary address was removed
and independently verified absent. The next host helper follows an alias
rename while retaining endpoint identity checks. Its diagnostic also prints
OF paths and modaliases: the old name filter omitted the PHY and cannot
establish whether `13200000.ufs` is the original or replacement host.

GrapheneOS B returned and was verified at 2026-10-29T14:05:48Z with expected
build/firmware unchanged. Capture closed cleanly: 1,609,285 bytes, zero serial
writes/errors, 118 feeds ending at 600608ms and heartbeats through 678.61s.
The feed cutoff is not a reset timestamp. Keep both jig cables attached.
See [stage71](ufs-read-only-stage71.md) for the corrected clock candidate.

Then use measured native geometry to select and back up an exact test
extent before the separately approved write/read/restore trial. The goal
remains UFS R/W, followed by encrypted Mobile NixOS. Production flake pin,
kernel recipe/config/lock and bootstrap derivation are unchanged.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-read-only-70/`.
