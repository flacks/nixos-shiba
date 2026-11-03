# Deliver the encrypted RAM root before Mobile unlock

Base: qualified device/SSH source at `535c7ae`; Mobile source layer
`nfv84klqfynncc2ikbjv5kd95nslr9xk`. Full Mobile hardware boot remains open.

1. Add one cooperative delivery task and an explicit dependency from the
   `mobile-root` LUKS task. Exercise the actual task resolver and dependency
   classes: an upload delayed beyond the resolver's ordinary 60-second limit
   must finish verification before LUKS can run. Model only network upload,
   file ownership/PID1 and the cryptsetup boundary in the host test.
2. Validate an attempt-bound protocol/size/ciphertext-hash/generation receipt,
   root-owned private RAM files, bounded helper completion and exclusive
   publication. Test refusal and lifetime boundaries after the valid path.
   The qualified ARM runtime lacks `File.link`; use argv-only `ln -T` with no
   force flag. Keep backing storage at `/run/shiba-ram-root/root.luks` outside
   systemd's shutdownRamfs directory.
   The exact minimal kernel has `SYSCTL=n`: generate the delivery nonce from
   checked `/dev/urandom` rather than assuming `/proc/sys/kernel/random/boot_id`.
3. Wire an opt-in Mobile module through `modules/module-list.nix`, a new source
   patch/package layer, the real evaluator and the experimental profile. Make
   generation validation run before boot-attempt accounting, SSH retirement
   and watchdog handoff. Legacy configurations remain disabled by default.
4. Add the host upload controller using existing authenticated SSH. Publish
   its receipt only after a closed payload transfer, bind the attempt nonce and
   exact generated system, and preserve failures without automatic retries.
5. Reconstruct the actual patch, evaluate real module/full ARM products and
   preserve the preceding 25 package identities. Qualify the actual ARM MRuby
   file/helper APIs and task behavior in private namespaces, then review and
   privately integrate the concrete source.
6. Build the actual initrd/root on the native builder after a fresh exact
   compiler/cache check. Measure complete root closure and compressed initrd
   geometry before choosing final size limits and preparing a hardware packet.

The payload must contain the complete generated store closure,
`nix-path-registration` and watchdog marker. Supply the ciphertext hash in an
authenticated post-build receipt to avoid an initrd/root hash cycle. Proposed
limits are 900 seconds for delivery, 120 for hashing and 3 GiB for payload;
measurements and runtime qualification are required before deployment.

This slice writes no phone partition. Stage83 retains its existing separate
pending question; earlier RAM-boot approvals do not authorize a new image.

Source validation is recorded in [the delivery notes](../mobile-ram-root.md).
The host/module suite and native selected-BusyBox task controls pass; full
initrd/root realization and a configured Mobile hardware boot remain open.

## Full OS integration findings

The exact kernel's missing SYSCTL boot ID also breaks normal systemd journal
storage and PrivateTmp setup; a delivery nonce does not fix those services.
The evaluated firewall is enabled while NETFILTER is absent. Qualify the
needed full Mobile kernel configuration separately before a full OS test.
The selected kernel supports gzip but not xz initrds. Its qualified ramdisk
address window is 15 MiB, so a compression change also needs kernel support.
The current `/run` tmpfs limit is 25%, about 2 GiB on declared 8 GiB hardware;
measure and align the payload/container/remaining-memory budget before using
the proposed 3 GiB policy ceiling. The exact raw ext4 producer is
`config.mobile.outputs.generatedFilesystems.rootfs`, including the system
closure and `/nix-path-registration`; it is not the partitioned disk output.
