# Disjoint ACPM queue layout

Stage42 closes a cached-layout validation gap before adding asynchronous RX.
The opt-in channel policy previously accepted individually bounded queues whose
payloads or index words overlapped the configuration header, descriptor table,
each other, or another admitted channel. A host enqueue/dequeue could therefore
overwrite metadata or another queue despite passing the SRAM bounds checks.

Discovery now checks the six extents of each admitted channel: two complete
payload rings and four index words. All must be mutually disjoint and outside
the complete configuration header and descriptor table; those metadata regions
must also be disjoint. Exact adjacency is valid. Validation uses the already
captured geometry and finishes before command-buffer allocation or mailbox
acquisition. The overlap predicate uses subtraction to avoid overflowing ends.
Unrestricted GS101 retains its historical layout acceptance.

This checks admitted host-visible geometry. Unopened firmware queue/buffer
offsets remain opaque; other firmware allocations, descriptor coherence/ABA,
relocation and actual firmware ownership remain unresolved. No IRQ handler,
mask write, mailbox compatible, PMIC request or board activation is added.

Four actual-C RED/GREEN regressions cover header, table, intra-channel and
cross-channel aliasing. The final UBSan replay covers 2464 cases, including all
six extent kinds, partial overlap, adjacency, sparse admission, opaque unopened
entries, legacy behavior, overflow-sized overlap inputs and all seven admitted
subsets of IDs1/2/4 using the captured Shiba descriptor table at its original
offset. The retained discovery, channel-policy and core/provider/client
lifetime tests pass. These are host models rather than firmware execution.

    python3 tests/acpm-disjoint-layout.py /path/to/linux

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-disjoint-layout-42/.

Stage41 return is now verified by ADB at 2026-10-27T00:10:10Z: GrapheneOS
2026102101, slotB, boot complete, unchanged bootloader/radio. Boot reasons remain
watchdog,apc,early / watchdog. Physical recovery method and reset count were not
reported; this does not establish a crash-free automatic recovery.

Next: asynchronous RX/interrupt-mask ownership, completion/sequence lifecycle,
and independent sustained APM clock/domain/firmware ownership. Then PMIC rails,
HSI0/repeater supplies/reset, PHY/glue/DWC3 and DMA/IOMMU/security precede RNDIS.
Production pin/config/lock/recipes and the kernel derivation stay unchanged.

Native qualification passes on pyrocene with persistent /var/cache/ccache,
explicit ARM builder and zero local jobs. All99 requested settings survive
Kconfig; the returned C/header files match the reviewed source and the actual
compiler command uses the ccache wrapper with -Werror. exynos-acpm.o is
21504bytes, little-endian AArch64 ET_REL, SHA256
a96104d71ee6d3aa158240154ea80c7acbc17f499d2905f4251754ffcafbafe2. Cache hits were not measured.
One built-in object only; no module link/MODPOST, Image or live ACPM activation.

Kernel: eff3a1dd0d8aa7f6a003feb7aa536b7f2bbd0962.
Derivation: /nix/store/92s9n9rvn56igbpq0bccw5prm2zidvwd-shiba-acpm-disjoint-layout-compile-review-7.3-rc7.drv.
