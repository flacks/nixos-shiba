# UFS filesystem and restore kernel profiles

Completed source/native slice: both profiles and four defaults normalized;
both Images linked with matching embedded configs, strong flock/crypto support
and eight strict object/compiler audits each. Independent artifact assessment
accepted the results. See [native evidence](../ufs-kernel-profiles.md).
Image construction, packed qualification and hardware remain separate.

Continue [filesystem qualification](2026-10-31-ufs-filesystem-qualification.md)
after native qualification of both workers and the receiver/PID1 source. Build
both exact debug kernels; do not substitute model tests or one profile for the
paired recovery contract. Stage81 final GrapheneOS B verification is pending;
no new phone action belongs to this work.

Use reviewed canonical Linux03fedd271ce9b27bc5ea085a10d276f5d68d03cb, updating
only the Linux flake lock node. Preserve existing config fragments. Derive two
new fragments from config-crypto-ram: filesystem disables READ_ONLY and selects
FILESYSTEM_TEST, release7.3.0-rc7-shiba-ufs-fs1; restore retains READ_ONLY and
selects IMAGE_RESTORE_TEST, release7.3.0-rc7-shiba-ufs-restore1. Other write modes,
BSG/SG and crypto offload must stay disabled. Keep all crypto, USB and watchdog
prerequisites and the finite debug harness unchanged.

1. Test and implement pkgs/kernel/verify-ufs-profile.py for selected guard,
   inactive n-or-absent exclusions, required built-ins, release and malformed
   duplicate config refusal. Run tests/ufs-kernel-profile.py. Strict generic
   request retention and existing watchdog exclusions remain in effect.
2. Add config-ufs-filesystem/config-ufs-image-restore and four packages.nix
   outputs, config plus Image for each. The exact production Image outputs add
   -Werror for eight relevant storage/watchdog/USB/clock objects and retain their
   objects/saved commands under audit/. Existing outputs retain their recipes.
3. Pin only Linux to the exact reviewed commit, evaluate native-only derivations
   and inspect actual CC/HOSTCC wrappers and embedded persistent /var/cache/ccache
   exports. Review source, integrate/private-push canonically before realization.
4. Explicit PyroceneSSH2222/localjobs0 only. Normalize the two new and four
   existing configs; require requested features retained, new guard modes off in
   defaults and correct role/release in new profiles. Then build both Images
   using exact output derivations and proven ccache. Keep terminal state/results
   per attempt; observation timeout never triggers a restart.
5. Verify Image/vmlinux AArch64, matching normalized/embedded config, exact
   release, strong flock and crypto symbols, retired paths absent, and eight
   actual saved object commands using the expected ccache compiler with -Werror.
   Review build controller/qualifier separately from source where appropriate.

Kernel compilation is not boot or persistence proof. Afterward pack the native
userspace closure into both reviewed/frozen Android boot images, prepare the
UART-key-pinned host packet and concrete restore-only failure route, verify
stage81 B health, then ask for fresh full64 MiB approval. No backup bytes in
Git/store and no Android/OTA between the proposed phases. Full encrypted Mobile
NixOS allocation/unlock/recovery/systemd/stage2 watchdog remain later work.
