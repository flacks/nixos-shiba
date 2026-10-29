# Stage70: corrected UFS candidate, hardware pending

Stage69 proved RAM SSH still works, but UFS found zero disks. The
[stage69 record](ufs-read-only-stage69.md) traces this to OF population
ordering and a missing Zuma pinctrl prerequisite. Stage70 fixes those
concrete defects; it has not been booted on the Pixel.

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

Stage69's GrapheneOS B return is now verified, with its expected build and
firmware unchanged. Fresh read-only Android checks also passed for stage70.
The final plan SHA256 is
`4bed9269646edfeb56d653b17ae79bccd406845392e867c8bb08d4517082719e`;
preparation froze the image/evidence bindings without rebooting the phone.

Next: final frozen-plan review and one newly approved stage70 RAM boot.
Keep both jig cables attached. Once evidence is saved,
physical Fastboot/Start may return promptly; there is no need to repeat
stage69's ten-minute watchdog observation. The unchanged600s feed cutoff
and900s UART bound remain the fallback. No stage70 approval exists yet.

Then use measured native geometry to select and back up an exact test
extent before the separately approved write/read/restore trial. The goal
remains UFS R/W, followed by encrypted Mobile NixOS. Production flake pin,
kernel recipe/config/lock and bootstrap derivation are unchanged.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-read-only-70/`.
