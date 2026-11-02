# Kernel package interface for headless Mobile boot

`kernel-stage2-mobile` is a separate output over the qualified read-only stage2
kernel. NixOS applies a kernel override API and assembles module metadata even
when all boot drivers are built in. The earlier bootstrap output exports
Image/config/release/audits but omits the built-in tables needed for lookup.

The new output keeps the same configuration, kernel source and driver audits.
A deterministic reference build disables stdenv's self-RPATH and pins the
compiler's random-seed input to the original fixed profile. The adapter uses
those same controls. Its install hook copies genuine Kbuild modules.builtin and
modules.builtin.modinfo, then builds kmod indexes. Empty modules.order is
permitted only with CONFIG_MODULES=n. It checks Image, vmlinux, System.map,
config and kernelrelease byte-for-byte against that reference, rejects an
Image containing a Nix store path, and requires native kmod dry-run
resolution of loop, dm_mod, dm_crypt, ext4, configfs, libcomposite, usb_f_rndis
and u_ether. No module load is attempted.

The first native build compiled successfully but failed its original A3 Image
comparison. The retained bytes isolate the difference to a vDSO self-RPATH,
dependent ELF metadata and build IDs; config, release and System.map match.
The generic stdenv inserts `$out/lib`, so renaming the output changed the Image
despite identical make flags. `NIX_NO_SELF_RPATH=1` removes that input; simply
setting NIX_DONT_SET_RPATH does not remove an already supplied self-RPATH.
The separate reference preserves strict byte comparison without overwriting
the Image, pinning a historical runtime path, or masking binary differences.
Its Image is a new native qualification target, not the historical A3 Image.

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

The corrected native reference and adapter pass. Their Image, vmlinux,
System.map, config and release match byte-for-byte; the eight audited objects
also remain byte-identical to the original fixed profile. Image is 8,616,448
bytes (effective footprint 8,978,432), SHA256
`d3a630d276bcb41ab0d4e74092206077f543dda40b5712123a41abefd011888c`.
It has no store path or vDSO RPATH/RUNPATH/NEEDED entry. All 72 built-in table
rows reconstruct from genuine modinfo and all eight native kmod lookups pass.
The two builds completed in 95.3s through verified persistent native ARM ccache.
All 24 package identities are unchanged by this documentation update.

Evidence is under `~/Sources/linux/pixel8-shiba/artifacts/`
`mobile-kernel-interface-20261102/`: source review4, native preflight/build/
assessment2, native review1 and the protected native-kernel-2 snapshot of 35 files.
The failed first build and its complete causal comparison remain preserved.

This does not yet supply the full generated Mobile initrd, a device/root
closure or hardware runtime proof. The next boundaries are in the
[headless boot plan](plans/2026-11-02-mobile-headless-boot.md).
