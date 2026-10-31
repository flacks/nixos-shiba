# Compact userspace for the UFS debug images

The already qualified filesystem-flush, original-restore and receiver binaries
name their original Nix glibc loader and library paths. Copying them directly
into the compact initramfs would leave those paths missing. ufs-debug-utils
extends the existing crypto-debug-utils recipe and uses the pinned Mobile
extra-utils builder to copy, strip and relocate the whole dependency set.

The payload contains the existing Dropbear/keygen, cryptsetup, dmsetup,
mke2fs, e2fsck and debugfs plus the three UFS helpers. Existing recipe defaults
and all sixteen preexisting package drv/output identities are unchanged.
The worker C/shell source, kernel profiles and all input pins are unchanged.

Source b153dc5ac2110a75a40b1a47411c491392500257 passed review and was privately
pushed before native realization on explicit Pyrocene SSH2222/localjobs0.
The output is
/nix/store/4w910yckac6bkljcahnnlljbbaiqxi63-extra-utils-shiba-ufs-debug,
derivation ac4058f3hgmf88v1s6z1g5gwfdkv2gdn-extra-utils-shiba-ufs-debug.drv.
The native build checked all ten executable ELF machines, exact relocated
interpreter/RPATH, and loader resolution entirely within its copied libraries.
Each actual helper received a forbidden argument and returned its structured
cohort refusal before any device path; restore reported zero writes and the
receiver published nothing. Independent assessment also verified all36 returned
ELF files and the native artifact/source bindings.

Native records are in
~/Sources/linux/pixel8-shiba/artifacts/ufs-packed-utils-20261031/.
These checks prove relocation and safe entry. Full packed authentication,
regular-file crypto, script placement and both actual boot images still need
qualification. They do not prove a physical filesystem or restore. No original
backup bytes belong in Git or the Nix store. The paired images, host packet,
restore-only failure route, stage81 final GrapheneOS B check and fresh full64MiB
approval remain before another device experiment.
