# ACPM SRAM discovery bounds

Stage 30 in 96d775a04351413d14c86afcfebae99adbdba168 bounds the existing GS101 ACPM core's SRAM
discovery. This continues the transport prerequisite for Shiba's S2MPG14/HSI0
supply path; no Zuma compatible or board/PMIC child is enabled.

Before mapping, the resource must be memory, its physical start word-aligned,
and its size at most U32_MAX. The signed init offset must be nonnegative and
fit the complete 28-byte header before conversion to size_t. The extent cap
also bounds existing u32 slot multiplication once a payload span is validated.

The captured count/table offset must describe a complete aligned descriptor
table before allocation or descriptor access. For each descriptor, ten used
words are captured once with readl, preserving endian handling. Four index
words and both qlen*mlen payload regions must fit the mapped extent. Pointer
setup uses these same captured values, with AP/FW queues reversed as before.

The range predicate uses subtraction/division, avoiding overflowing sums or
products. Empty spans preserve aligned offset==extent. All index words still
need four bytes, including inactive descriptors. Geometry rejected by stage29
does not allocate unreachable saved-RX buffers; this also prevents qlen0 with
a huge message size from bypassing the span-based allocation bound.

All descriptors, buffers and mutexes are prepared before acquiring the first
mailbox. A bad later descriptor therefore acquires no transport. The mailbox
cleanup action is registered after buffers, so LIFO cleanup releases channels
while their buffers and channel array still exist. Allocation, registration,
partial mailbox and child-publication failures retain normal unwind behavior.

3,386 actual-C UBSan cases pass: 3,136 wide-product arithmetic-oracle cases and
250 actual probe/discovery/lifetime cases. Tests cover header/table truncation,
alignment, wide/negative init offsets, resource type/size, every queue region,
zero spans, unusable geometry, all 130 allocation failures of a two-channel
model, partial acquisition, devres order, and captured fields changing after
their first read. Stage29's 563 actual transfer cases pass unchanged.
OF/MMIO/allocation/devres/mailbox boundaries are modeled; this is not hardware
or concurrent-kernel execution.

    python3 tests/acpm-sram-bounds.py /path/to/linux
    python3 tests/acpm-transfer-bounds.py /path/to/linux

Independent review replayed those cases, added 11 lifetime/empty-layout cases,
and rejected 17 mutations. These checks retain the same modeled boundaries.

Native pyrocene qualification passed with KCFLAGS=-Werror, explicit ARM64
builder and max-jobs 0. The compiler wrapper was checked for persistent
/var/cache/ccache before building. All 98 requested settings survived; all
96,102 returned source entries matched the integrated commit, including modes
and symlinks. One AArch64 ET_REL exynos-acpm.o is 18,640 bytes,
SHA256 9777d6cc3f41c5fb2465132b7850c47d10efb6419115fdaebd440597796ae336.
Derivation: /nix/store/b1dxs82clynn9v0k7s9zkhh78a8wpkaz-shiba-acpm-sram-bounds-compile-review-7.3-rc7.drv.
This qualifies one built-in object; no MODPOST, kernel link, Image or wire
test. Production configuration, pins, lock and recipes remain unchanged.

Spatial validity does not establish a coherent firmware snapshot, nonaliasing,
ownership, meaningful channel contents, or firmware readiness. Bounds-valid
overlap remains accepted by this predicate. Firmware can change descriptors
after capture; driver pointers use captured values without a coherence claim.
Zero-channel publication and current GS101 child policy remain unchanged.

Next: validate channel ID/type/alternate-mailbox semantics and supported-profile
overlap/ownership; resolve Zuma's qlen>=3/two-element headroom versus current
one-element spacing. Real mailbox clock and interrupt-mask ownership, explicit
Zuma child policy and sequence/completion lifetime also precede activation.
Then the real S2MPG14 rail and HSI0 domain owners, upstream clocks and repeater
1.8 V/RESETB still lead to combined USB2/RNDIS qualification. Production pins
remain at stage22. No Image, phone or firmware operation occurred.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-sram-bounds-30/.
