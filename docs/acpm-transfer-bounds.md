# ACPM transfer bounds before Zuma activation

Stage 29 fixes three existing ACPM core functions in 233db9123cbb24fba98220918ad1416d4969014b. It is a
transport prerequisite for the S2MPG14 supply path needed by HSI0 USB2, with
the existing GS101 profile retained. It does not add Zuma matching or children.

Requests now require at least one TX word, a destination for nonzero RX count,
word-aligned message geometry and at least two queue slots. Word counts are
compared with message capacity by division, avoiding size_t multiplication
overflow. Malformed shape returns EINVAL before queue MMIO or publication.

Observed TX front is checked before modulo/slot selection. RX front and rear
are checked before the empty test or payload access, including an invalid
equal pair. Queue-space polls reject invalid RX-front/TX-rear observations as
EIO before preparation, payload copies, TX-front publication or doorbell.
An invalid index differs from a valid next index, so it ends the existing
space predicate; the subsequent bounds check rejects it.

The checks validate observations. They do not freeze firmware or guarantee
that later queue state remains valid. A request already published when a
later RX or mailbox error occurs may have taken effect. This change does
not retry, reset rings, repair state, release uncertain sequence ownership,
or latch a new fault policy. Existing spacing and sequence behavior remain.

563 actual-C UBSan cases pass. They exercise malformed pointers/counts and
geometry, SIZE_MAX boundaries, valid smaller/full messages, queue lengths
2 through 16, wrapping TX/RX, empty queues, payload/cache/ACK handling, full
queue timeouts and invalid indices appearing after full-queue polls.
The actual request/wait/RX functions run against modeled MMIO, polling,
mailbox and preparation/completion boundaries. This is not concurrent kernel
execution, real polling timing, firmware ABI acceptance or wire proof.

    python3 tests/acpm-transfer-bounds.py /path/to/linux

Independent review also replays all 563 cases with the actual kernel polling
macros, passes 20 additional polling/final-read edge cases and rejects 11
guard-removal/overflow mutants. Source review has no blocking findings;
the source diff is checkpatch-clean. Private commit packaging still needs
wrapped description prose and truthful DCO signoff before upstream submission.

Native pyrocene qualification passes with persistent /var/cache/ccache,
local jobs 0 and KCFLAGS=-Werror. All 98 requested settings survive Kconfig.
The AArch64 ET_REL exynos-acpm.o is 18,064 bytes, SHA256
46a2d7fc966e576d4ab04e4ef6b4da9def9dd8e2b0305f29fa981cce2c99407a.
All 96,102 returned source entries match the pushed Git commit.
Derivation: /nix/store/cpilzq646y03q5lz8bl09h75yzl41xck-shiba-acpm-transfer-bounds-compile-review-7.3-rc7.drv.
One built-in object only; no MODPOST/module link, Image or hardware claim.
Exact source NAR and object identity are in native-result.json.

The pinned vendor audit establishes source correspondence: framework IPC
table offset/count at bytes 8/24, 72-byte descriptors, reversed firmware/AP
queues, sequence bits 21:16, INTGR1 at 0x40, and the four-word PMIC format.
IPC channel 2 and speedy channel 0 for stock S2MPG14 are different concepts.
These correspondences do not establish the resident firmware layout or
authorize reusing the GS101 compatible on Zuma.

Next ACPM activation gates:

- Validate init-data, descriptor table, index words and payload ranges within
  the declared SRAM resource, with checked sizes, alignment and overlap rules.
- Validate channel index/descriptor ID, uniqueness, hardware ID range,
  queue/buffer type and alternate-mailbox semantics.
- Resolve vendor qlen >= 3 and two-element RX-front headroom. This fix keeps
  mainline's one-element rule and accepts qlen 2; it does not claim Zuma parity.
- Model real mailbox pclk and masking ownership. Mainline masks all sixteen
  AP interrupts; vendor masks polling channels while async channels exist.
- Give a Zuma profile explicit child policy. Current probe creates a GS101
  clock device and populates DT children; it must not bind arbitrary PMICs.
- Qualify sequence reuse and uncertain completion before PMIC operations.

Then add the real S2MPG14 supply owners and HSI0 domain, together with the
upstream clock and repeater supply/reset wiring already tracked. Production
pins remain at stage 22. No Image, board activation or phone action occurred.

Vendor source: soc/gs 057ab18a9cc0e318538b419eafc565a7fbe1d320.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-zuma-acpm-29/.
