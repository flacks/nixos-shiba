# Fit the complete encrypted RAM root

The qualified A10 plain root is 1,678,721,024 bytes with 66,637,824 bytes free.
At least 16 MiB of LUKS2 offset/metadata would bring it to 1,695,498,240 bytes.
Prior mainline UART reports about 6.1 GiB early available memory, so the current
25% `/run` quota is nearer 1.5 GiB. A 3 GiB receiver maximum cannot make it fit.

1. Set an explicit 3 GiB tmpfs cap, retain the existing mount flags, limit the
   accepted ciphertext to 2 GiB and add 256 MiB of generated filesystem padding.
   The cap reserves no RAM in advance; the remaining quota accommodates runtime
   state and volatile journals. Preserve the complete closure/registration.
2. Evaluate the real module products and verify all 28 existing package IDs and
   the exact qualified kernel identity remain unchanged. Review source, then
   rebuild only the changed root/initrd products on the native builder.
3. Measure those actual outputs, fsck the new root read-only and verify init,
   registration and watchdog marker. Check filesystem free space, xz load fit
   and the container size including the actual LUKS data offset. Stop before an
   upload if any actual size exceeds the declared limits.
4. Construct and independently reopen/hash a disposable complete LUKS2 image
   outside Git/Nix, with a private test credential and owned mapping lifetime.
   Reuse instantnoodle's custody, no-replay and cleanup lessons. Do not replay
   its historical migration worker or format any phone partition.
5. Pack and review the concrete RAM boot image and delivery/unlock/recovery
   transaction before requesting its separate hardware scope. Stage83's one
   pending cold-filesystem question remains independent.
