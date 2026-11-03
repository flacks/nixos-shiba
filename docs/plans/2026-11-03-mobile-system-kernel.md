# Kernel support for the configured headless system

Base: `ce21c62`, including the reviewed RAM receiver and uploader. The existing
stage2 kernel passes NixOS's 22 predicates but lacks SYSCTL, NETFILTER and IPv6.
The evaluated firewall uses IPv6 and nft-backed iptables. PrivateNetwork units
also need network namespaces for their requested isolation.

1. Record a failing evaluation of the actual headless configuration for these
   capabilities. Keep all 26 existing package identities fixed at this base.
2. Add a separate read-only system kernel profile with SYSCTL, IPv6, network
   namespaces and the nft/conntrack/xtables support consumed by that firewall.
   Reuse the existing native build and audit machinery. Preserve physical UFS
   read-only policy, disabled restore/test paths, MODULES=n and watchdog rules.
   Keep old normalized config and built-in validator bytes unchanged.
3. Normalize only on native Pyrocene after checking the exact CC and HOSTCC
   wrappers and persistent sandbox cache. Check every requested Kconfig value,
   the normalized delta and guard predicates before compiling an Image.
4. Parameterize the existing Mobile adapter by a fixed named profile, retaining
   its old default. Require genuine Kbuild metadata, actual config/release,
   native kmod lookups and deterministic no-self-RPATH reference equality for
   the new profile too. Select it in the actual evaluator after normalization.
5. Review and integrate the concrete source. Then qualify the native kernel
   output and full configured initrd/root. Measure the existing gzip initrd
   before deciding whether xz support/compression is needed. The first measured
   gzip initrd is 16,763,419 bytes and exceeds the 15 MiB window; add RD_XZ and
   select single-threaded xz after confirming the rebuilt result fits. Measure the full
   ext4 root and LUKS overhead before setting RAM limits.

No hardware boot or partition write is in this build slice. Source checks and
builder fixtures cannot establish phone systemd/network/firewall/watchdog
behavior. Stage83 remains a separate pending cold-filesystem test.
