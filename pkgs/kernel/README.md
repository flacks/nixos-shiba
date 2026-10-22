# Shiba bring-up kernel

`kernel-config` normalizes all explicit settings; `kernel` builds Image/vmlinux.
Native ARM only, persistent `/var/cache/ccache`, explicit ARM builder and local
jobs disabled. Source revision is pinned by this flake.

Current candidate: `-shiba-wdt-feed1`, bounded CL0 WTCNT reload for 60 seconds.
The exact measured non-windowed state and a decreasing counter are required.
Control/reload/window, CL1, PMU and clocks remain untouched. Expiry stops feeding
and releases the mapping, leaving firmware watchdog recovery enabled.

The prior `-shiba-wdt-diag1` measured both banks. Probe06 confirmed 12 reloads,
60-second expiry and mainline heartbeats through 111.34 seconds. Driver status and experiment results: `docs/bringup.md`.
