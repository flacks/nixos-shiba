# Kernel package interface for headless Mobile boot

`kernel-stage2-mobile` is a separate output over the qualified read-only stage2
kernel. NixOS applies a kernel override API and assembles module metadata even
when all boot drivers are built in. The earlier bootstrap output exports
Image/config/release/audits but omits the built-in tables needed for lookup.

The new output keeps the same configuration, compiler flags, kernel source
and driver audits. Its install hook copies genuine Kbuild modules.builtin and
modules.builtin.modinfo, then builds kmod indexes. Empty modules.order is
permitted only with CONFIG_MODULES=n. It checks Image, config and kernelrelease
byte-for-byte against the qualified output and requires native kmod dry-run
resolution of loop, dm_mod, dm_crypt, ext4, configfs, libcomposite, usb_f_rndis
and u_ether. No module load is attempted.

Package metadata supplies the real Image/release, native cached stdenv, version
helpers and buildDTBs=false. Device trees remain externally supplied by the
separately qualified Android boot-container path. The NixOS defaults for
features, patches and randstruct seed are supported; nonempty requests are
refused because this fixed profile does not implement them.

The empty feature map advertises no optional NixOS switches, but its mere
presence makes pinned NixOS skip required-kernel-config assertions. Consumers
must import kernel.nixosModule: it checks every actual consumer predicate
against the normalized config and refuses an erased requirement list. The
checked-in config is copied from the qualified normalization and byte-checked
against the actual build, avoiding evaluation-time kernel realization by IFD.
Existing strict profile checks still run in the underlying build. The fixed
eighteen systemd checks do not establish arbitrary future consumer requirements.

Callers pass the three override controls explicitly to callPackage. Otherwise
nixpkgs' kernelPatches registry is injected instead of the function's empty
default. The focused test exercises the actual pinned NixOS kernel option and
its linuxPackagesFor extension, rather than a simulated override function. It
forces actual NixOS assertions and the device-tree default, and proves an
incompatible BSG request and force-cleared requirements are rejected.
All1843 config values are compared with an independent parse of the actual
normalized file. Mixed-case FONT_8x16 requirements exercise both enabled and
disabled predicates, avoiding silent loss of valid Kconfig names.

All22 existing package identities are preserved. Source evaluation passes;
native realization, genuine table checks and byte identity are pending.
This does not yet supply the full generated Mobile initrd, a device/root
closure or hardware runtime proof. The next boundaries are in the
[headless boot plan](plans/2026-11-02-mobile-headless-boot.md).
