# Pixel 8 mainline RAM bring-up kernel

This native aarch64 target establishes a reproducible compiler/configuration
baseline for the private `linux-shiba` fork. It does not yet contain a Zuma device
tree or the missing clock, PHY/repeater and other board support. Its output is not
a flashable Pixel image.

The earlier `-shiba-bringup` baseline reached a minimal RAM initramfs on the
Pixel 8 using a separately verified v2 boot image and stock DT bundle. Two
subsequent inventories captured an inherited APC watchdog reset after roughly
80 seconds. USB/RNDIS and the normal UART are still unproven.

The `-shiba-wdt-diag1` revision enables `SHIBA_BOOT_WDT_DIAGNOSTICS`, a temporary
read-only kernel diagnostic. It checks the measured Shiba root compatible and
both watchdog DT resources, reserves/maps them, samples control/reload/count/
window registers twice with timestamps, then unmaps/releases them. It does not
read the write-only interrupt-clear register, feed/disable a watchdog, change
clock/PMU state, or create a watchdog device. Kconfig excludes it when watchdog
support is enabled.

This revision passed native pyrocene compilation and its own RAM boot on
2026-10-22. All nine CPUs, init, the complete inventory and four watchdog
snapshots were captured. Cluster 0 counted down with reset enabled and window
mode off; cluster 1's count did not move across its 114 ms sample despite the
local enable bit. Those observations do not prove PMU routing or safe servicing.
GrapheneOS 2026101601 returned on A with unchanged firmware and a watchdog boot
reason. No watchdog servicing or RNDIS is implemented by this change.

The temporary image SHA-256 is
`6e5dc5489cd302bae590d5c9003d97137f05909de2e263533015f71091355a7d`.
[Measured registers, build identity and recovery evidence](https://wiki.tailnet.4ray.co/wiki/research/view/Devices/Pixel8/EarlyBoot/)
are recorded separately from this package. A later revision needs its own boot
qualification.

The configuration requests only the early RAM userspace, diagnostic and USB
dependencies needed for bring-up. Existing Exynos/GS101 drivers are enabled as
compile references; enabling them does not establish Zuma compatibility. Modules
are disabled so the future early debug channel cannot accidentally depend on an
unavailable persistent root. Every explicitly requested setting must survive
Kconfig, and `olddefconfig` must leave the normalized result unchanged.

Use `packages.aarch64-linux.pixel8-kernel-bootstrap-config` first. Inspect its
derivation for native `aarch64-linux`, the `ccache-links-wrapper` compiler and the
existing persistent `/var/cache/ccache` overlay. Build with explicit native
`ideal`/`pyrocene` builder specifications from `/etc/nix/machines` and local jobs
disabled. The full `pixel8-kernel-bootstrap` target shares the same profile and
additionally compiles `Image`, `vmlinux` and `System.map`.

Do not infer a successful hardware boot from either derivation. Before a RAM
trial, validate the complete boot image and agree on the UART capture window and
jig-detach cue. Keep the jig off the phone throughout the subsequent GrapheneOS
boot, then reconnect after unlock. Next work is a bounded inherited-watchdog handoff, followed by the board
providers and integration of a proven
configuration with the maintained Mobile NixOS kernel builder and stage-1 services.
