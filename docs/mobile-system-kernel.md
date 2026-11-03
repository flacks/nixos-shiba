# Kernel for the configured headless Mobile system

`kernel-system-config` and `kernel-system-mobile` add a separate
`7.3.0-rc7-shiba-mobile-ro1` profile. Existing kernel outputs keep their prior
identities. The actual Mobile evaluator selects this profile for both stages.

The earlier minimal kernel passes NixOS's generic predicates but cannot serve
the configured system's boot-ID or firewall consumers. The system profile adds
SYSCTL, IPv6, nf_tables/conntrack/xtables compatibility and network namespaces.
The pinned firewall uses nft-backed `iptables` and enables IPv6 rules.
NET_NS supplies the isolation requested by PrivateNetwork units. The exact
Linux tree provides `/proc/sys` directly under SYSCTL; it has no PROC_SYSCTL
Kconfig symbol.

Physical UFS remains read-only; restore/filesystem/raw test paths and BSG stay
disabled. The watchdog configuration and existing USB, SCSI, PHY and Shiba
settings are preserved. No new hardware driver or partition writer is enabled.

The configured gzip initrd built as
`6656lzwjyp3lyjnmi7d3f43ikfc82a7m-mobile-nixos-initrd-google-shiba`: 16,763,419
bytes compressed, 48,569,344 bytes expanded. This exceeds the qualified 15 MiB
ramdisk window. The new profile includes RD_XZ; the headless profile requests
single-threaded xz with Mobile's CRC32 stream. Rebuild and measure that actual
initrd before claiming a fit. Its complete root payload remains separate.

Native config-only normalization on Pyrocene retains all 152 requested settings,
then leaves the result unchanged under olddefconfig. The committed normalized
config is copied from that exact output. The 176 existing USB/SCSI/PHY/watchdog/
Shiba values checked by the delta audit are unchanged. Configuration admission
requires the system capabilities and refuses physical write/BSG/module bypasses.
The Mobile adapter requires genuine Kbuild built-in metadata and native kmod
lookups for the eight earlier drivers plus six firewall components.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mobile-system-kernel-20261103`.
`system-capability-red-1.json` records the previous kernel's missing features;
`native-normalization-1.json` records the exact new config. Source/config checks
do not establish a compiled Image, xz fit, full system boot or hardware behavior.
The next gates are independent source review, native Image/reference/adapter
qualification, actual initrd/root sizing and an explicitly scoped RAM boot.
