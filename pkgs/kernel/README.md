# Shiba bring-up kernel

`kernel-config` normalizes all explicit settings; `kernel` builds Image/vmlinux.
Native ARM only, persistent `/var/cache/ccache`, explicit ARM builder and local
jobs disabled. Source revision is pinned by this flake.

The `-shiba-regmap1` candidate adds bounded normal I2C callbacks and the fixed
revision diagnostic via regmap/I2C core. Host/native checks and the fixed revision04/RX2 hardware path pass; other
transfer shapes and TCPC policy remain pending. See `docs/hsi2c11-regmap.md`.

Earlier `-shiba-peric1-clk1` booted with a read-only inherited USI11 CCF
provider. Stock clock lookup/prepare/enable and both calculated rate reads
pass; I2C stays blocked pending Zuma/USI-v2 adaptation. Native build and image
validation passed;79 settings retained. All13 pinctrl providers,56 GPIO banks
and ranges still pass. Runtime IRQ delivery remains unqualified.
System sleep and fixed-regulator probing are disabled; see `docs/pinctrl.md`.

The bounded CL0 WTCNT reload remains unchanged, with a 60-second lease.
The exact measured non-windowed state and a decreasing counter are required.
Control/reload/window, CL1, PMU and clocks remain untouched. Expiry stops feeding
and releases the mapping, leaving firmware watchdog recovery enabled.

The clock provider reserves both CMU regions before reading its23-register
allowlist twice per callback. It exports only stock USI11 IDs0x585/0x57c;
prepare/enable validate inherited state. No rate/parent/gate/reset writes.
The earlier snapshot diagnostic is disabled to avoid resource overlap.

The prior `-shiba-wdt-diag1` measured both banks. Probe06 confirmed 12 reloads,
60-second expiry and mainline heartbeats through 111.34 seconds. Driver status and experiment results: `docs/bringup.md`.
