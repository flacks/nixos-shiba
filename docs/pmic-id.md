# Fixed PMIC-ID boot canary — 2026-10-27

Stage56 prepares one S2MPG14 CHIPID read toward the HSI0/repeater USB supplies.
Pinned Google soc/gs057ab18a9cc0e318538b419eafc565a7fbe1d320 establishes IPC2,
Speedy0, TOP/type0 and register0x0b. Register0 is VGPIO, not CHIPID. The command
is003f000b,0,0,timestamp with sequence63; read function0, return status in
word1[31:24], data in[15:8]. No PMIC register write is available in this canary.

The default-off SHIBA_PMIC_ID late-init path validates exact stock Shiba DT,
reserves CMU_APM/mailbox/SRAM together before mapping, then requires the verified
watchdog cutoff. Every MMIO read/write checks cutoff readiness/identity and the
same min(now+250ms,cutoff-5s) deadline with local IRQs disabled. Completion checks
the deadline again without MMIO. Checks cannot abort hung accesses or firmware/
NMI latency; no new continuous physical clock/domain/firmware hold is claimed.

The layout is fixed to measured table0x9224/count16/channel2 descriptor0x92b4,
qlen5/mlen16, AP TX3c2e8/3c2ec/3c2f0 and RX3c288/3c28c/3c290. All18 descriptor
words must match. No firmware-provided offset becomes an address. Both rings
must be empty and stable with valid indices and vendor two-element headroom;
preexisting/late observed channel2 pending state terminates before publication.
Unrelated channels, plugins and indirect buffers remain untouched.

One request uses four payload writes, then a write barrier, TX-front publication
and readback, then one bit2 doorbell. Polling has a finite iteration cap and the
same transport-wide deadline. Only one matching response can be consumed: exact
command/sequence, reserved fields and timestamp echo. Echo is an extra fail-closed
canary guard; vendor submission code does not prove firmware echoes word3.
Foreign or malformed responses are neither consumed nor ACKed. A full barrier
precedes matched RX-rear publication; W1C is bit2 only, followed by status flush,
queue/context/layout/status rescan. New arrivals terminate without another ACK.
The inherited mask is read and compared, never written. Clock/power state is
observed only. No IRQ, generic ACPM provider or PMIC child is registered.

There are at most eight IPC SRAM/mailbox writes. Phase flags record issued MMIO
stores, not proof of firmware completion. Failures after partial payload, front,
doorbell or rear publication remain uncertain; no rollback, retry, ring repair,
sequence reuse or reopening occurs. Firmware can complete after timeout. Empty
snapshots/echo checks do not prove a cross-boot stale-firmware or ABA fence.

737 whole actual-C UBSan cases pass, covering resources, all per-access cutoff
withdrawal/change/expiry including final completion, all25 ring positions,
metadata/CMU/index failures, foreign/error/missing responses, mask preservation,
posted-front readback and post-W1C arrivals. The no-op feature and two late-state
regressions failed before correction. Strict scoped checkpatch is0/0/0.
Independent review adds19 controls and rejects five compiled mutants. Kernel
source: `32e3110472b3be1b07aa7554cdcbade74ee573ee`.
The first native attempt exposed the kernel current macro colliding with the
local index-array name. The identifier-only rename is covered by the host
harness with that macro defined; failed build evidence is retained privately.
Native AArch64 compilation passed with `-Werror` for the driver and a full Image/
vmlinux link; all97 requested settings survived Kconfig. Release is
`7.3.0-rc7-shiba-pmicid1`. The exact driver object is
10016 bytes, SHA256 `5a369780506859a15342209050f29f921dbc38911c932959d36c7bf2bdd92beb`.
The 5734400-byte legacy-v2 RAM candidate is
`5014b1cadfaf6a0a37864b2c7f5c4b617e877a0f4c1e5f59845129381b965ebc`.
Independent unpack/raw extent, LZ4, initramfs and signed four-DTB bundle checks
pass. The explicit Pyrocene native builder used the persistent ccache wrapper;
cache hit counts were not measured. Production derivation is unchanged.

The UART parser checks exact command/response/target, phase9/eight writes, all
publication flags, preserved mask, clear owned status, supported unchanged route,
watchdog/feed/init/heartbeat ordering. It passes55 cases/all1279 truncated
prefixes. The qualified watcher freezes acceptance/error/35s separately from
read-only recovery capture until Android verification or240s. Keep the jig
attached throughout; a stale host ADB server may need one kill/start after Android
returns. No stage56 boot is approved or performed; last actual mainline is55,
with GrapheneOS2026102101/B return verified and the stage55 approval consumed.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-id-56/.
After this canary, qualify S2MPG14 LDO19/9/8 for USB/repeater, HSI0, repeater1.8V/
RESETB and PHY/glue/DWC3/DMA-IOMMU. The stage39 external ALV/genpd model remains
specific to its retained-owner prototype, not an invented early-boot gate.
Production pin/config/lock remain unchanged; sustained Mobile NixOS and RNDIS
are still development targets.
