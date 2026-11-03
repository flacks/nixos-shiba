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
single-threaded xz with Mobile's CRC32 stream. The actual native xz initrd is
12,601,776 bytes and fits after page alignment. Its expanded archive exactly
matches the inspected gzip archive. Its complete root payload remains separate.

Native config-only normalization on Pyrocene retains all 152 requested settings,
then leaves the result unchanged under olddefconfig. The committed normalized
config is copied from that exact output. The 176 existing USB/SCSI/PHY/watchdog/
Shiba values checked by the delta audit are unchanged. Configuration admission
requires the system capabilities and refuses physical write/BSG/module bypasses.
The Mobile adapter requires genuine Kbuild built-in metadata and native kmod
lookups for the eight earlier drivers plus six firewall components.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mobile-system-kernel-20261103`.
`system-capability-red-1.json` records the previous kernel's missing features;
`native-normalization-1.json` records the exact new config. Native artifact
review accepts the compiled Image/reference and eight audited objects/commands:
the Image is 9,497,088 bytes, effective footprint 9,895,936 bytes, SHA256
`697407c602f39271d447c06f8e1616a1b859d235a0afc58c8272e17fd1738f60`.
Genuine Kbuild metadata records 85 built-ins and all 14 native kmod checks pass.
The actual stripped loader/BusyBox from the initrd passes six receiver cases.

The complete generated plain ext4 root also built and passes read-only fsck;
registration and the actual init/watchdog marker match their store artifacts.
It is 1,678,721,024 bytes with 66,637,824 bytes free. Existing mainline UART
shows about 6.1 GiB early available RAM, making `/run`'s 25% cap nearer 1.5 GiB.
The plain root already exceeds that conservative allowance before LUKS overhead.
Adjust the tmpfs/upload limits and filesystem headroom before constructing the
encrypted container. No actual SSH authentication, DM unlock, watchdog transfer
or Mobile hardware boot is established by these builder artifacts.

Stage86 reached the encrypted RAM root and systemd on the phone, but the first
OpenSSH connection reset before authentication. The actual ARM OpenSSH10.6p1
executable reproduces that reset when setitimer returns ENOSYS; its log reports
`login grace time setitimer failed`. The control emits an SSH banner. The
qualified kernel had POSIX_TIMERS=n, which removes setitimer. The system profile
now requests and requires POSIX_TIMERS=y. Native normalization also selects
POSIX_CPU_TIMERS_TASK_WORK; auxiliary clocks and PTP remain disabled. The
physical UFS guard and disabled module/restore/write-test paths are retained.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/stage2-openssh-timers-20261103`.
The native probe uses a temporary RAM host key and one loopback connection per
control in a retired private unit. It does not authenticate, boot a phone or
prove stage2 SSH/PTY. A fresh candidate still needs hardware qualification.
Stage86 is closed with GrapheneOS B and host cleanup verified. Its separate
modprobe activation failure with MODULES=n is recorded for follow-up.
