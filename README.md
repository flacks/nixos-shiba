# Shiba Mobile NixOS

Nix build, board integration and working notes for running Mobile NixOS on a
Google Pixel 8 ("Shiba", Zuma/Tensor G3). The kernel source is the private
`jean/linux-shiba` repo; the per-topic evidence lives in `docs/` and under
`~/Sources/linux/pixel8-shiba/`.

## Where it stands

- GrapheneOS owns slot B on the phone; the permanent split gives Android 32 GiB
  of userdata and Linux a 196.83 GiB LUKS2 root on the `nixos-root` partition.
- The installed NixOS root boots in a RAM boot: verified GPT layout, kernel
  write grant, SSH unlock of `mobile-root`, systemd stage 2 and the watchdog
  handoff.
- The early panel console is proven on hardware: simpledrm/fbcon show text and
  the LUKS prompt, after the display handoff probe unmasks DECON0's inherited
  trigger.
- The qualified HSI2C11 adapter registers, and the first read through it
  (the eUSB2 repeater revision, `0x03`) succeeded.
- The USI2_HSI0 SPI topology for the touch controller builds; binding the
  touchscreen, brightness and slot A boot are still open.

The phone currently boots GrapheneOS normally; Linux runs from RAM boots
(`fastboot boot`) pending the slot A work.

## How it fits together

Everything is composed in layers over a few shared sources:

- `flake.nix` pins each kernel tree by revision. `linux-shiba` is the bring-up
  branch; display/touch work uses `linux-shiba-display`.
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

- [Driver state and next experiments](docs/bringup.md)
- [Physical encrypted root](docs/physical-root.md)
- [HSI2C11 / I2C path](docs/hsi2c11.md)
- [Full history of probes and stages](docs/history.md)

Raw captures, firmware and per-trial device records stay outside Git under
`~/Sources/linux/pixel8-shiba/`.
