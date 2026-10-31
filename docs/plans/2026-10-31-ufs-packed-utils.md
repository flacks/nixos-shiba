# Compact userspace for the paired UFS images

Follow the paired-kernel and physical-filesystem qualification plans. The three
already qualified native helper binaries still name their original glibc loader
and Nix library paths; copying those ELF files into the compact archive alone
would fail. Reuse the pinned Mobile extra-utils builder to copy dependencies,
strip and relocate the complete executable/library set into one payload.

1. Parameterize the existing crypto-debug-utils recipe with optional name and
   additional package entries. Its defaults must reproduce the exact qualified
   crypto-debug-utils derivation and output. Keep all existing package outputs,
   Linux/Nixpkgs/Mobile pins and worker source unchanged.
2. Add ufs-debug-utils combining the seven existing utilities and the three
   native filesystem-flush, restore and receiver helpers. Missing helper copies
   fail the build. Retain the finite PID1/runtime scripts as separately verified
   native package inputs when packing each image.
3. Verify all ten actual ELF machines, relocated interpreter/RPATH, and native
   loader dependency resolution within the new payload. Execute each helper
   with a deliberately forbidden argument and require its structured cohort
   refusal. That argument short-circuits before every device/backup operation.
   These checks prove relocation and safe entry only, not the storage worker.
4. Review/integrate/private-push source before native realization, after the
   current paired-kernel controller has terminated. Evaluate unchanged old
   output identities. Use explicit Pyrocene SSH2222/localjobs0; no local ARM.
5. Pack and independently inspect both actual archives/images. Run the complete
   packed native userspace/authentication/regular-file crypto qualification,
   including helper entry and new scripts. This later isolated native check is
   required even when the package's relocation checks pass.

No phone action, original-backup embedding or physical-device access belongs
to this package. Stage81 final GrapheneOS B verification, paired-image review,
host packet, restore-only failure route and fresh full64MiB approval remain.
