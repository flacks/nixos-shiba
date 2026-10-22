# Shiba Mobile NixOS

Pixel 8 / Zuma driver bring-up. Kernel source stays in private `jean/linux-shiba`;
this repo owns its Nix build, board integration and working notes. The parallel
OnePlus 8 port stays in `nixos-instantnoodle`.

The current kernel boots a small RAM initramfs and registers all 13 Zuma pinctrl
controllers / 56 GPIO banks. A read-only PERIC1 provider now resolves both stock USI11 clock IDs and
passes prepare/enable checks. Eight I²C controllers remain blocked at clock lookup.
Mobile NixOS stage 1 and USB/RNDIS remain pending.
No full NixOS configuration is exported yet.

Probe08 captured inherited PERIC1 state and all 56 GPIO ranges. Probe09
qualified both inherited USI11 clocks without changing clock hardware.
Probe10 captured two identical 14-register HSI2C11/USI-v2 snapshots.
USI-v2 and the Zuma I²C variant remain next; see `docs/clocks.md` and
`docs/hsi2c11.md`.

- `pkgs/kernel/`: minimal kernel build/configuration.
- `nix/`: native ARM persistent ccache profile.
- `docs/bringup.md`: driver state and next experiments.

Evaluate `.#packages.aarch64-linux.kernel-config.drvPath`, then `kernel.drvPath`.
Check native aarch64, `ccache-links-wrapper` and `/var/cache/ccache`. Build with
explicit pyrocene/ideal specifications and `--max-jobs 0`.

Raw captures, firmware and per-trial device/recovery records stay outside Git
under `~/Sources/linux/pixel8-shiba/`.

Host checks take the kernel C source pathname:
```sh
python3 tests/watchdog-handoff.py /path/to/shiba-boot-wdt-handoff.c
python3 tests/watchdog-worker.py /path/to/shiba-boot-wdt-handoff.c
```
These exercise the actual predicate/worker with mocked MMIO and time; hardware
qualification remains separate.

Zuma table/stock-pin validation:
```sh
python3 tests/pinctrl-zuma.py /path/to/linux --self-test
```

Clock snapshot scope and cleanup checks (mocked DT/MMIO):
```sh
python3 tests/peric1-clock-snapshot.py /path/to/shiba-peric1-clock-snapshot.c
```

Inherited clock provider checks (actual C decoder/callbacks, mocked reads):
```sh
python3 tests/peric1-inherited-clocks.py /path/to/linux/drivers/clk/samsung/clk-shiba-peric1-state.h
python3 tests/peric1-clock-callbacks.py /path/to/linux/drivers/clk/samsung/clk-shiba-peric1.c
```

HSI2C11 snapshot gates and resource lifetime (actual C, mocked boundaries):
```sh
python3 tests/hsi2c11-snapshot.py /path/to/linux/drivers/soc/samsung/shiba-hsi2c11-snapshot.c
```
