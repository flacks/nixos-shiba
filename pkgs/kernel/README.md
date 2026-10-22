# Shiba bring-up kernel

`kernel-config` normalizes all explicit settings; `kernel` builds Image/vmlinux.
Native ARM only, persistent `/var/cache/ccache`, explicit ARM builder and local
jobs disabled. Source revision is pinned by this flake.

Current `-shiba-cmu-diag1` booted and captured two identical read-only clock
snapshots for HSI2C11. Native build and image validation passed. All 13 pinctrl
providers, 56 GPIO banks and their range geometry were captured.
Runtime IRQ delivery and a functional clock provider remain unqualified.
System sleep and fixed-regulator probing are disabled; see `docs/pinctrl.md`.

The bounded CL0 WTCNT reload remains unchanged, with a 60-second lease.
The exact measured non-windowed state and a decreasing counter are required.
Control/reload/window, CL1, PMU and clocks remain untouched. Expiry stops feeding
and releases the mapping, leaving firmware watchdog recovery enabled.

The clock snapshot reserves both CMU regions before reading its 23-register
allowlist. It neither registers clocks nor changes clock, reset or I2C state.

The prior `-shiba-wdt-diag1` measured both banks. Probe06 confirmed 12 reloads,
60-second expiry and mainline heartbeats through 111.34 seconds. Driver status and experiment results: `docs/bringup.md`.
