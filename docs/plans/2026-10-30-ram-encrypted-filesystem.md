# Disposable encrypted RAM filesystem fixture

Use the qualified crypto-ram kernel and compact crypto-debug-utils. This is the
next prerequisite for encrypted Mobile NixOS, not an installer or substitute
for real UFS filesystem persistence.

1. Fixed no-argument worker: private tmpfs backing64MiB, loop0 only, one fresh
   shiba-ram-crypto-80 LUKS2 mapping, ext4 payload, flush/unmount/close, wrong
   password rejection without a mapping, reopen/fsck/mount/content readback.
2. Bind actual regular-file/filesystem and loop/mapper/mount identities before
   data operations. Keep physical UFS nodes read-only. Cleanup only verified
   owned resources, and record cleanup failure rather than remove an unknown
   mapper or loop. Public fixture credentials are not installed-root policy.
3. Launch from actual PID1 after normal watchdog ownership; close inherited FD3
   in the worker. Slow commands run as bounded foreground children while PID1
   keeps feeding. SSH failure alone never proves worker retirement.
4. Test real tmpfs file boundaries, malformed kernel metadata, command failures,
   wrong-password success and corruption; replay with the actual packed native
   ARM BusyBox and tools in isolated modeled namespaces. Builder DM/loop control
   must never be opened. Real mapped I/O remains a separate phone milestone.
5. Independently review exact source, integrate/private-push canonical, then
   pack/validate a concrete image with the already qualified kernel. Request
   fresh artifact-scoped hardware approval only after the image and observer
   are ready. Keep both jig cables attached during the future capture.

No phone control or persistent storage allocation belongs to source development.
The stage79 nominal reset discrepancy remains unresolved; no timer control or
count/divider arithmetic changes are part of this fixture.
