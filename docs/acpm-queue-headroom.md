# ACPM per-profile queue headroom

Stage31 in aeef1a4aabb85d2f69aff8f7c30a2ae94380ddf4 makes RX-front spacing an explicit match-data
policy. The existing GS101 profile selects one entry and retains its minimum
two-entry queue. A two-entry spacing policy is exercised through modeled
match inputs and actual core C; no current compatible selects it. This is
preparation for Zuma, whose complete transport profile remains pending.

The pinned Google soc/gs transport at
057ab18a9cc0e318538b419eafc565a7fbe1d320 rejects qlen<3 and waits while
(tx_front+2)%qlen equals RX-front. TX-rear checking and publication still use
(tx_front+1)%qlen. The previous core compared both indices with +1. That
source difference is not evidence of a GS101 runtime defect.

Probe accepts only spacing 1 or 2 before mapping SRAM and stores it before
channel discovery. TX always advances one entry. For spacing 2 the RX
comparison advances the already wrapped next-TX index once, avoiding direct
u32 front+2 overflow. TX-rear is still compared with next-TX. Both transfer
and saved-response allocation require qlen>spacing; rejected transfer
geometry fails before queue MMIO and does not allocate unused RX storage.

40,774 actual-C UBSan cases cover both policies, every front/RX-front/TX-rear
combination for lengths 0..16, delayed and invalid observations, a three-entry
serialized exchange model, the real GS101 match initializer, and large
wrapped index arithmetic. Those large-index checks are function arithmetic
tests, not admitted SRAM layouts. All 563 transfer cases retain the legacy
one-entry policy. Discovery now has 3,392 cases: the prior 3,386 plus six
policy/storage/minimum-geometry controls; 3,136 are wide arithmetic-oracle
cases. These are modeled boundary tests, not concurrent kernel execution.

    python3 tests/acpm-queue-headroom.py /path/to/linux
    python3 tests/acpm-transfer-bounds.py /path/to/linux
    python3 tests/acpm-sram-bounds.py /path/to/linux

The headroom runner reuses the transfer fixture's modeled I/O, mailbox,
locks, preparation and completion. It extracts the real wait/transfer/RX
functions and GS101 match data. Discovery extracts the actual probe and
match-data struct. Host polls use a bounded timing model; these tests do not
establish physical timing or firmware ownership.

Independent review replayed the cases with actual kernel poll macros,
added 12 final-read expiry/invalid cases, and rejected nine mutations.
18,495 admission comparisons agree with the pinned vendor send prefix for
spacing 2. Vendor panic is modeled as rejection; this compares admission,
not full vendor send, timing, locking or firmware execution.

Native pyrocene qualification passed with KCFLAGS=-Werror, max-jobs0 and
the persistent /var/cache/ccache compiler wrapper checked before building.
All 98 requested settings survived Kconfig, and all 96,102 returned source
entries matched the reviewed commit including modes and symlinks.
exynos-acpm.o is AArch64 ET_REL, 18,880 bytes,
SHA256 750fac4fd6ffc21665d40cd707f32570337cdfb1fece1e4c8a64f92eaac53ddc.
Derivation: /nix/store/jrmxqbr9hcic80cf6v5rf1gdcxfd4rxr-shiba-acpm-queue-headroom-compile-review-7.3-rc7.drv.
This qualifies one built-in object; no MODPOST, kernel link, Image or wire
test. Cache-hit counts were not measured.

Admission observations do not fence firmware or continuously enforce queue
occupancy. RX draining, sequence ownership, uncertain completion, retries
and mailbox error semantics are unchanged. A request may have taken effect
if a later mailbox or response operation fails.

Before a Zuma compatible selects spacing 2: establish descriptor ID/index
mapping, hardware range, uniqueness, queue/type/alternate-mailbox policy and
ownership/overlap; resolve real mailbox clock and IRQ-mask ownership and
explicit child policy. Then real S2MPG14/HSI0 domain owners, upstream clocks,
repeater supply/RESETB and combined PHY/glue/core plus DMA/IOMMU/security
still precede USB2/RNDIS. Production config/pins/lock/recipes are unchanged.
No Image or phone/partition/firmware/modem action occurred.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-queue-headroom-31/.
