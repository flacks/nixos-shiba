# GPT diagnostic runtime

Continue the accepted original-GPT kernel/worker path. Reuse the qualified
Image and worker; keep the existing diagnostic packages and kernels unchanged.
The new image starts RNDIS, authenticated SSH and the existing 900-second PID 1
watchdog service. It creates an empty private RAM asset directory and never
starts the writer automatically. No phone action is part of this work.

## Private asset delivery

Add a fixed-cohort, no-argument stdin receiver. Receive exactly 45,056 bytes
(24 KiB primary plus 20 KiB backup), require EOF and the same source-pinned
hashes as the accepted worker, then publish `originals.bin` without replacement
as a root-owned 0400 single-link file. All files stay under the held private
0700 RAM directory. A once marker prevents duplicate receivers. Input waits
have a finite deadline; diagnostics contain only status and counts. The receiver
has no device path, grant operation or worker launch.

First exercise the actual C with synthetic RAM assets: successful publication,
short/long/corrupt input, stalled input, occupied paths, permissions, symlinks,
second receiver and injected publication failures. Check refusal before any
filesystem access for the real forbidden-argument entry.

## Runtime and compact payload

Add a separate GPT PID 1 entry and library using the existing RNDIS setup,
SSH authentication and watchdog ownership conventions. Validate exact role,
release and PID 1, prepare a dedicated bounded tmpfs, and close inherited
watchdog descriptors in children. Preserve the qualified scripts. Tests cover
wrong roles, preparation failure, descriptor ownership and absence of automatic
writer admission after asset publication.

Add native ARM packages for the receiver/runtime and minimal relocated debug
utilities: Dropbear, Dropbearkey, the accepted worker and receiver. Check every
actual ELF loader/RPATH/library and safely exercise real entry refusals.
Build on Pyrocene with local jobs disabled; no kernel realization is needed.

## Image and acceptance

Assemble a separate Android v2 diagnostic from accepted Image, stock DTB,
BusyBox and owner public keys using the established addresses. Verify the full
archive membership, exact source/ELF bytes, loader paths, applet links,
load-window margins and unpacked kernel/ramdisk/DTB. Exercise the packed native
runtime boundary where available; distinguish modeled sysfs/UFS from real
process/authentication checks. Raw GPT assets never enter Git, Nix or the image.

Obtain independent source and actual-artifact review, integrate the exact
source privately, and update task 6, XWiki and the chronological notebook.
Compilation/packing does not qualify a phone boot or metadata write. Separate
read-only recovery/parser controls, surviving-copy repair and safe bootloader
retention remain required before requesting a hardware experiment. The proposed
32 GiB Android allocation remains unapplied.
