# ACPM explicit channel admission

Stage34 prepares a restricted transport profile without adding a Zuma
compatible or changing the board. GS101 keeps legacy discovery, its one-entry
RX spacing, the gs101-acpm-clk child and DT child population.

An optional match-data policy names a nonempty subset of 16 channel IDs.
Before any client mailbox request, discovery validates the descriptor count,
ID/index correspondence, per-ID field bit, known late-init/SACPM flags and
queue/buffer type for every entry. An admitted entry must be a normal polling
queue, have word-sized nonzero messages, enough ring entries for the selected
RX spacing, and bounded/aligned queue payload and index ranges. A missing or
malformed selected channel rejects the entire probe.

Unselected descriptors receive no queue pointers, response buffers, locks or
mailbox handles. Their fixed descriptor words are read from the bounded table;
their queue/buffer/indirect offsets are not followed or spatially validated.
Their owner field is not interpreted as ownership authorization. The public
transfer API rejects an unopened channel before queue MMIO, sequence
preparation or publication. Cleanup releases only acquired transport, before
its response buffers. The clock child and DT child population are separate
match-data choices; a future profile can select neither.

The stage33 16-descriptor fixture exercises every 16-bit mask. Only nonempty
subsets of IDs 1/2/4 satisfy this restricted normal-queue policy. PMIC uses
IPC2; speedy0 and queues9/10 have late-init flags, and SACPM14 uses an alternate
mailbox. This result identifies compatible descriptor shapes, not permission
to issue requests. The fixture relocates the descriptor table in modeled SRAM
while preserving its captured queue offsets and geometry.

Source-extracted C tests use UBSan and modeled MMIO, devres, mailbox and child
registration. The original core fails the opaque-buffer discriminator; the
new public guard also has an observed RED/GREEN test. The final policy suite
covers 65,656 discovery cases plus unopened/admitted transfer controls.
Retained suites cover 3,392 SRAM discovery, 563 transfer and 40,774 RX-spacing
cases. These are host models, not concurrent kernel or firmware execution.

    python3 tests/acpm-channel-policy.py /path/to/linux
    python3 tests/acpm-sram-bounds.py /path/to/linux
    python3 tests/acpm-transfer-bounds.py /path/to/linux
    python3 tests/acpm-queue-headroom.py /path/to/linux

Native pyrocene qualification passed with KCFLAGS=-Werror, explicit builder
and max-jobs0. The compiler wrapper's inner script selects persistent
/var/cache/ccache; cache-hit counts were not measured. All 98 requested
settings survived Kconfig. The returned driver source matches the reviewed
commit 7fa56ea94bd963ca492b2e610e67ec49b5154767. exynos-acpm.o is AArch64
ET_REL, 19856 bytes, SHA256
f36899caaf2a324e7302ba5f4f2bcc7d37f0307cb01a6b7e9c465e5a3b449eab. This qualifies one built-in
object, with no MODPOST/module link, Image, DT binding or hardware proof.
Independent source review passed with seven added edge cases and six rejected
mutants; the retained-test harness warning was fixed before final replay.

Activation still needs the mailbox provider's real clock/power and IRQ-mask
ownership. The generic provider writes a full mask during its own probe;
client validation cannot prevent that independent side effect. The captured
poll mask 0x4797 is an observation, not an authorized programming value.
Queue/table aliasing, firmware coherence/ABA, live-index ownership and
sequence reuse/uncertain completion remain unresolved. A request can take
effect before a later transport error.

After transport ownership: real S2MPG14 LDO19/9/8 and HSI0 domain/clock holds,
repeater 1.8 V/RESETB, then combined PHY/glue/DWC3 with DMA/IOMMU/security must
precede USB2 enumeration and RNDIS. No phone action, Image, persistent write,
firmware/modem/eUICC change or production pin/config/recipe change belongs to
this slice. The latest hardware proof remains stage33. Its later 2–3 recovery
reboots and kernel_panic,bug report remain separate and unattributed.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-channel-policy-34/.
