# Shiba Mobile NixOS

Nix build, board integration and working notes for running Mobile NixOS on a
Google Pixel 8 ("Shiba", Zuma/Tensor G3). The kernel source is in
`jean/linux-shiba`. Topic notes live in `docs/`.

## Where it stands

The [handheld profile](docs/handheld.md) starts the installed NixOS system.
`fastboot boot` supplies a temporary kernel and initrd. The encrypted root
and the installed NixOS generation live on internal UFS storage.

- Stage 1 checks the provisioned layout, grants writes to `nixos-root`,
  and offers a Goodix touch keyboard and authenticated USB SSH for LUKS.
- Stage 2 runs systemd with the inherited display, Shoreline backlight,
  USB networking and watchdog handoff.
- The read-only RAM profiles remain available for recovery and experiments.

GrapheneOS remains the normal power-on path. Slot state changes with Android
updates. Check both slots before planning autonomous boot. Neither slot is
reserved for this profile.

## How it fits together

Everything is composed in layers over a few shared sources:

- `flake.nix` pins each kernel tree by revision. The handheld build applies
  `patches/shiba-handheld.patch` to `linux-shiba-display`.
- `packages.nix` derives each kernel from a qualified base config plus a small
  fragment (`pkgs/kernel-*/config`), and Kconfig normalizes the result. Role
  guards (`verify-profile.py`) reject a config that weakens its profile.
- Mobile NixOS sources are patched in `patches/` and evaluated by
  `nix/evaluate-shiba.nix`, which selects the RAM-root or physical-root profile
  and the kernel for that role.
- `devices/google-shiba/` is the board definition; `modules/` and `profiles/`
  add policy on top; `tools/` holds the host-side image and audit helpers.
- `tests/` exercises the real C and Ruby against modeled kernel boundaries;
  hardware qualification stays separate.

## Common commands

Evaluate, then build on the aarch64 builders with ccache:

```sh
nix eval --raw .#packages.aarch64-linux.kernel-root-mobile.drvPath
nix build --max-jobs 0 --builders '@/etc/nix/machines' \
  .#packages.aarch64-linux.kernel-root-mobile
```

Host-only checks take a checkout path:

```sh
python3 -B tests/display-probe-kernel-config.py
python3 -B tests/hsi2c11-topology.py ../linux/pixel8-shiba/worktrees/shiba-display-handoff-probe
python3 -B tests/spi20-topology.py ../linux/pixel8-shiba/worktrees/shiba-display-handoff-probe
```

Stock boot audit and image reproduction are in
[docs/stock-boot-audit.md](docs/stock-boot-audit.md); the physical-root
procedure is in [docs/physical-root.md](docs/physical-root.md).

## Documentation

- [Handheld build, unlock and boot milestones](docs/handheld.md)
- [Driver bring-up notes](docs/bringup.md)
- [Physical encrypted root](docs/physical-root.md)
- [HSI2C11 / I2C path](docs/hsi2c11.md)
- [Full history of probes and stages](docs/history.md)

Raw captures, firmware and per-trial device records stay outside Git under
`~/Sources/linux/pixel8-shiba/`.
