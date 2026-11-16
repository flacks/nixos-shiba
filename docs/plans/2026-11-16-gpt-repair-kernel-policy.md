# Kernel enforcement of the original-layout repair role

Continue the saved next slice after the accepted userspace C repair core. Add a
separate, default-off kernel admission policy for exactly one repair victim.
This is source/model/native-object work; no Image, phone operation, private
original input, physical write, provisioning or new hardware authority follows.
The 32 GiB Android allocation remains unapplied.

## Design and choices

Reusing the original four-block grant would touch the survivor during primary
repair. Widening that grant would change an accepted experiment's authority.
Use a separate state, role-aware sysfs attribute and pre-DMA predicate, while
preserving the old marked policy/transport blocks and old APIs. Keep the new
pure policy in a separately marked block of the existing shared header rather
than introducing another include layer. These are implementation choices for
the already selected role-bounded policy slice.

The new default-off `SHIBA_UFS_GPT_REPAIR_TEST` option requires read-only UFS,
built-in UFS and exclusion of every other write profile, including the original
GPT test. Exclusion of the old GPT flag is one-way to avoid a Kconfig cycle.
New admission must also refuse inconsistent enabled-mode combinations. Every
normal disk stays read-only.

One global spinlocked state lives for the kernel boot, outside controller
objects. The first arm latches primary or backup; one consumed bit covers both
roles. Close consumes even unused state, preserves role/counters and never
refills. Reset, unbind and replacement host objects cannot rearm. Closing cannot
cancel or retire a command already admitted.

The separate sysfs attribute accepts exactly `primary`, `backup` or `0`, with
at most one trailing newline. It rejects legacy `1`. Retain CAP_SYS_ADMIN,
exact Shiba controller/LUN0/native-4-KiB identity, live/read-only disk, exact
original userdata partition 34 and absence of partition 35. Reuse the existing
userdata validator without changing its body or old store. Open the bdev before
taking disk->open_mutex. Closing remains possible before partition/geometry
checks, so changed scan state does not trap an armed grant.

Primary writes are native LBAs 2, 3, 4, 5, then 1. Backup writes are 62436347
through 62436350, then 62436351. Only passthrough no-option one-block WRITE(16)
with a 4096-byte payload and all-zero whole-LUN SYNCHRONIZE CACHE(10) qualify.
First flush closes writes to its step; only a flushed step can advance. Retain
four write/four flush admissions per step, including HOST_BUSY/redispatch before
DMA: at most 20 writes/80 KiB and 20 flush admissions. These are ceilings; the
synchronous userspace core still submits only five writes and five flushes.
Failed/denied requests must not refill or change role. No retry is added.

Dispatch denial must precede host-state handling, holds and DMA mapping. Kernel
admission does not authenticate payloads, establish exclusive producer ownership,
prove synchronous completion/durability or release bootloader quarantine.
The existing userspace core retains both archive authentications, live-copy
classification, checked flushes/readbacks and survivor comparisons. A future
repair image needs the already tested bare `gpt` fallback option; missing
partition 34 refuses rather than weakening the geometry gate.

## Work and verification

1. Capture genuine host RED using the actual old policy refusing the first
   primary-repair write, then add the new actual C state/predicate and its
   primary vertical GREEN. Mirror backup and exercise role/order/budget/close,
   impossible configs, CDB flags/direction/length/LUN/controller/geometry, all
   step ceilings and no refill after reset/replacement objects.
2. Add separate sd attribute and UFS binding in Linux files
   `include/linux/soc/samsung/shiba-ufs.h`, `drivers/scsi/sd.c`,
   `drivers/ufs/core/ufshcd.c`, `drivers/soc/samsung/Kconfig`. Execute extracted
   actual C sysfs and routing functions with explicit modeled kernel adapters;
   verify capability/token/metadata/open-error/lock/reference cleanup and
   pre-DMA placement. Preserve old controls against the new source.
3. Independently connect the unchanged userspace repair core to the actual new
   kernel predicate through a public RAM transport. Verify both roles, fixed
   sequence, refusal/closure and bounded command failure/cancellation. Do not
   duplicate the existing full 407-control engine suite or mock validity flags.
4. Add a separate source input, native check-only package and native config/
   object outputs in Nix. Keep all 41 old package drv paths unchanged; never
   retarget `linux-shiba-gpt`. Compile real sd/ufshcd objects with the exact
   persistent ccache/native-aarch64 gate and explicit Pyrocene port 2222/jobs 0.
   No Image realization. Local source overrides are pre-publication evidence;
   final native qualification must use the published, exact new source pin.
5. Freeze each repository's index/parent/tree/binary-diff identity and obtain
   independent review. Publish the source fork first, pin it narrowly downstream,
   verify final native outputs, privately integrate both clean canonical
   checkouts and retire only owned worktrees. Update concise developer notes,
   board and XWiki after actual results. Physical repair and bootloader retention
   stay separate gates.

Host models use native x86 cc/UBSan; packaged runners use plain compiler/binary
argv without RTK dependency. All orchestration shell commands use RTK. Keep
ephemeral paths normalized in installed reports and retain real RED/GREEN
records under artifacts/gpt-repair-policy-20261116, never in Git or Nix inputs.
