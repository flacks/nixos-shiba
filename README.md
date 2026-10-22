# Shiba Mobile NixOS

Pixel 8 / Zuma driver bring-up. Kernel source stays in private `jean/linux-shiba`;
this repo owns its Nix build, board integration and working notes. The parallel
OnePlus 8 port stays in `nixos-instantnoodle`.

The current kernel boots a small RAM initramfs and registers all 13 Zuma pinctrl
controllers / 56 GPIO banks. Eight I²C controllers now reach clock lookup;
PERIC1 clocks are next. Mobile NixOS stage 1 and USB/RNDIS remain pending.
No full NixOS configuration is exported yet.

The current build adds a read-only PERIC1 clock snapshot; its hardware test is
pending. The qualified driver baseline and next clock work are in `docs/clocks.md`.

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
