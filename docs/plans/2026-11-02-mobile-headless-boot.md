# Complete headless Mobile boot on Shiba

The goal remains working UFS/RNDIS/SSH in an encrypted Mobile NixOS system.
Diagnostic hardware tests and source/native prerequisites do not yet prove
that full boot. This plan continues the existing owner-authorized port; it
does not authorize a new phone boot or storage mutation.

## Grounded boundaries

Canonical nixos-shiba is abff107. Qualified Mobile source is
mxxwxh4pnzxw4ay4dzzsa8jbjfws2i8i, based on private Mobile b9bc743 plus headless
and watchdog layers. Pinned nixpkgs is q2n6j7zr3dj0487amp5r11rail9bcmgn-source.
The parallel OnePlus repository is6ac5da4 with a pre-existing daily-apps edit;
leave it untouched. Reuse its encrypted-loop backing mount under
/run/initramfs and generic LUKS/SSH/generation contracts, not its provisioning,
Keymaster, wrapped secrets or historical partition transactions.

Mobile's module list feeds NixOS eval-config and generates boot config, extra
utilities, additional Dropbear/network/USB tasks and the MRuby init. A5 compiled
only the base tasks=[] init, so this full generated path is still unqualified.
Dropbear creates its host key in RAM, uses authorized public keys and disables
forwarding. Stage2 must retain the gadget and manage its static address/SSH.

The qualified static link is usb0, target 172.16.88.2/30 and host 172.16.88.1.
Generic Mobile currently guesses among rndis0/usb0/eth0, uses an implicit
ifconfig netmask and starts udhcpd. Make the Shiba binding explicit and keep
legacy defaults available. Stage2 currently has no independent gadget owner
in these Mobile modules; avoid creating competing gadget/lease writers.

The read-only kernel has all required core drivers built in and MODULES=n.
Its package currently exports Image/config/release/audit files but omits the
genuine built-in metadata. NixOS kernelPackages also applies an override API
with kernelPatches/features/randstructSeed. Supply a real compatible package
interface that rejects unsupported changes. Do not invent module tables or
claim capabilities absent from the actual kernel.

The generic Mobile BLK_DEV_BSG=yes request conflicts with the guarded Shiba
profile. Reconcile the actual board selection explicitly when composing it;
do not turn off the read-only guard to satisfy the generic fragment.

## Ordered work

Steps 1 and 2 now have source/native qualification. The kernel's new no-self-
RPATH Image and interface are qualified together; static-network task tests
model OS boundaries. The complete configured system and handset boot remain
unproven. Evidence is in mobile-kernel-interface-20261102 (native2) and
mobile-static-network-20261102 under the Shiba artifact directory.

1. Add a separate kernel-stage2-mobile output over the qualified read-only
   profile in packages.nix and pkgs/kernel-mobile. Preserve all22 old outputs.
   Export the actual Image/release and genuine modules.builtin/modinfo generated
   by Kbuild. Empty modules.order is valid only with MODULES=n. Add NixOS
   override metadata/API; reject nonempty patches/features/seed requests.
   The first native adapter exposed stdenv's output-dependent vDSO self-RPATH.
   Qualify a new no-self-RPATH reference with an explicit original-profile
   compiler seed, then require the adapter's Image/vmlinux/System.map/config/
   release to match that reference byte-for-byte. Preserve the original
   normalized configuration and release; do not claim the new Image is the
   old A3 Image. Prove actual kmod dry-run resolution for the built-in boot
   drivers. No loadable module or live modprobe operation is involved.
2. Extend an isolated Mobile source layer with explicit static interface,
   netmask and DHCP policy, plus gadget identity/MAC where needed. Execute
   actual reconstructed task code and Nix options at modeled OS boundaries;
   preserve existing source/package defaults and stage83 bindings.
3. Compose the google-shiba headless device/profile using the real native
   kernel interface, authenticated Dropbear, headless LUKS and watchdog owner.
   Use actual NixOS/Mobile module evaluation, not a placeholder task or kernel.
   Compile all generated tasks, validate config/contents/extra-utils closure,
   and measure the real compressed initrd against the Android boot layout.
4. Build the real stage2/root closure and verify generated network/SSH/watchdog
   ordering. The first full-system hardware target can retain read-only UFS
   with a RAM-backed encrypted root; persistent allocation and OTA policy
   remain separate work requiring a concrete reviewed storage plan.
5. Only after artifact/source/native review, prepare a concrete one-RAM-boot
   hardware scope for actual adoption, positive SSH unlock, switch-root and
   systemd takeover/failure resets. Stage83's existing pending question remains
   separate; never reuse its approval or old consumed trial scopes.

Before any kernel-capable realization, inspect the exact CC and HOSTCC ccache
wrappers and verify persistent /var/cache/ccache in the native builder sandbox.
Use explicit Pyrocene aarch64 builders/localjobs0; no cold/local/QEMU build or
cache clear. Review/integrate source before realization, preserve immutable
receipts and distinguish API/model/native evidence from hardware acceptance.
