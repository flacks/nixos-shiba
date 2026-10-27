# Mailbox boot handoff — 2026-10-27

Stage55 completed the bounded RAM test toward a single channel-2 PMIC-ID
transaction. It observed the actual AP interrupt mask and pending status,
which were not established by descriptor polling flags. No PMIC request is
submitted by this image.

The independent PLL_ALV_DIV2_APM provider and genpd are requirements of the
stage39 retained-owner prototype. Available source does not establish them as
universal prerequisites for early Zuma bring-up: pinned CAL supplies nominal
400MHz/EMPTY_CAL_ID, and GS101 uses fixed APM roots without a genpd attachment.
GS101 has different rates/layout. Missing Zuma control/domain data neither
establishes permanently-on hardware nor requires inventing Linux providers.
Use the explicit boot-handoff diagnostic path for early PMIC work; keep sustained
runtime ownership and firmware power coordination as separate development work.

The packaged ACPM clock-init fragment sets FUNCSRC0/FUNC1 at its own a5401004/
a5401000 addresses and controller-option bits. This is packaged instruction
evidence, not proof of physical aliases or a live ownership contract. The
inspected EL3 post-handshake PLL prefix addresses TOP PLL_SPARE rather than an
identified APM ALV PLL. Firmware/disassembly stay outside Git in the private
stage53/stage55 artifacts.

The new default-off SHIBA_MAILBOX_HANDOFF observer:

- Validates exact stock Shiba/TOP/mailbox DT identities and reserves both
  CMU_APM15400000/8000 and mailbox15110000/1000 before mapping/reading either.
- Requires the published watchdog cutoff after a verified feed. Each MMIO read
  checks cutoff identity/readiness and time with local IRQs disabled. The access
  window ends after one second or five seconds before stop-feeding, whichever
  comes first. Sample completion checks the deadline again without MMIO.
- Takes two samples100ms apart: seven inherited route controls, mask/raw/masked/
  mask at28/2c/30/28, then the same seven controls. A supported inherited route
  precedes mailbox reads; pre/post route changes fail that sample. Partial
  records carry word counts. Both mappings/claims are released before output.
- Excludes CPU idle, CPU hotplug, system sleep, competing APM profiles, SRAM
  inventory, MAILBOX and ACPM protocol. It never requests IRQs, follows SRAM
  pointers, ACKs, rings a doorbell or writes mask/clock/power/PMIC registers.

MR/SR/MSR are sequential observations. An arrival between reads can invalidate
MSR == SR & ~MR without indicating corruption. Capture acceptance does not
require that relation or unchanged status/mask across samples. Their recorded
values guide the next canary; they grant no IRQ/mask/W1C authority. Equal CMU
samples do not establish coherence or continuous clock/domain lifetime. The
software deadline cannot abort a hung bus read or bound firmware/NMI latency.

Actual-C host verification passes104 UBSan cases, including no-op feature RED,
all per-read deadline withdrawals, final-read expiry, resource failure/unwind,
invalid routes and legitimate asynchronous arrivals. Independent review adds23
controls and rejects two guard-removal mutants. The final-read completion gap
was reproduced and fixed before integration. Kernel source:
`d84ad7bcffb4349caa6f27dfcfca1c50204e9b13`.

Native pyrocene qualification passed with persistent `/var/cache/ccache`, explicit
ARM builder selection and zero local jobs. All96 requested settings survived
Kconfig. The actual observer object compiled with `-Werror` and the ccache wrapper:
7176 bytes, SHA256 `edffeb409a3f0257453a0b91d6ccd75f7859788cbb89496cae3b7d6608515308`. Full Image/vmlinux
link passed; cache hits were not measured. Returned source and normalized config
match the reviewed candidate.

Release: `7.3.0-rc7-shiba-mboxobs1`. The packed legacy-v2/LZ4/gzip candidate is
5730304 bytes, SHA256
`bc4dd081e925a8cc0354859eb032634dabb8cd1b46e8d59ea591f2327971b4ff`. AOSP unpack and independent raw header/extents,
decompression, initramfs, address ranges and unchanged four-DTB bundle checks
pass. The exact image subsequently booted and passed the bounded diagnostic.
Production pin
`d9f87efe33507dbcce01f3eef92ab1b3c99f4173` remains unchanged. One image-specific
approval was consumed by one RAM boot; no further boot is authorized.

The UART observer requires both complete frames, exact release, verified first
watchdog feed, ordered init markers and a later heartbeat. It rejects malformed,
partial, duplicate, reset or panic records. It passes34 cases and all2808
truncated prefixes. Watcher/freezer checks cover collector closure, pending
prefixes, report errors and later recovery bytes outside the frozen mainline
window. Freeze the test window at acceptance/error/35s, then keep the same
read-only serial FD for recovery until exact Android verification or240s.
**Keep the jig attached throughout.** Intervening recovery reboots are expected;
use physical Fastboot/Start if needed, with no automatic extra boot command.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-mailbox-handoff-55/`.
The last actual mainline test is now stage55. Before entry, a read-only Android
check confirmed GrapheneOS2026102101/B boot-complete with unchanged bootloader/
radio. The ADB entry command timed out, but the expected fastboot endpoint then
appeared and passed the full gate; no entry command was repeated. The single
fastboot RAM boot returned0.

The frozen 28470-byte mainline window (SHA256
`66c64b0e0152eeae9fb2acfea41dd6240fef10fca8f77c88cd6ded3921642ae7`)
was accepted13.172s after host submission. Samples713/816ms returned0/4words,
MR/SR/MSR/MR all0. All four CMU snapshots were identical:0800=f11ff03f,
1000=1,1004=0,1808=0,20d4=00200000,211c=00200000,30c8=2. The first verified
feed was557ms with cutoff60556ms. Init and a later heartbeat were observed,
nine CPUs activated, and no panic/reset was captured in this frozen window.
These facts establish bounded boot access, not PMIC readiness or IRQ/mask
ownership. Recovery evidence is recorded separately from this prefix.

The jig stayed attached throughout. The same read-only UART FD continued until
240.178s, then closed cleanly:998655 total bytes, no collector errors and no serial
writes. After the frozen prefix it captured watchdog expiry, two LK welcome
markers and the stock6.1.177-android14-11-gce3dfc2513b1 banner; no Kernel panic
marker was captured. This is a byte-ordered partial recovery trace, not a complete
reset-count/cause or precise timing proof. A stale host ADB server needed one
kill/start; that changed no phone state. Final ADB at2026-10-27T21:40:30Z verifies
GrapheneOS2026102101/B boot-complete, unlocked bootloader and unchanged radio/
bootloader. Reasons:watchdog,apc,early / watchdog. Owner reports GrapheneOS
unlocked; no agent return reboot, flash, slot or firmware operation occurred.

Next, implement one fixed polling PMIC-ID canary with
transport-wide deadline checks and mask preservation. Avoid repeated name
inventories or an invented ALV/genpd dependency. Then qualify PMIC rails19/9/8,
HSI0/repeater supplies/reset and PHY/glue/DWC3 toward USB2/RNDIS. This image does
not establish sustained Mobile NixOS or USB networking.

Next: [fixed PMIC-ID canary56](pmic-id.md).
