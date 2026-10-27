# Fixed PMIC-ID boot canary — 2026-10-27

Stage56 booted mainline and completed one S2MPG14 CHIPID read: value `0x03`,
firmware return `0x00`. This opens the PMIC path toward HSI0/repeater USB supplies.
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
returns.

The actual transaction began at705ms and completed phase9 with all four phase
flags set and eight issued IPC stores. Request
`003f000b,00000000,00000000,000002c1` received
`003f000b,00000300,00000000,000002c1`: the timestamp echo guard passed in this run.
Mask before/after and post-ACK status were zero. Seven CMU route words matched
before/after. Verified watchdog feed was549ms/cutoff60548ms; all nine CPUs came up,
init and a later heartbeat at0.80s were captured. The26920-byte frozen mainline
window was accepted after12.988 host seconds, SHA256
`def0eb21d81ee60ac5f24e22274283a2f3419e92ea04714420c4ba2b6fc9835e`.
No panic/reset marker occurs in that prefix. Later recovery bytes are separate.

One approved ADB bootloader entry timed out; the expected Fastboot endpoint then
appeared without another entry command. One RAM boot returned exit0. The one-boot
approval is consumed. No agent return reboot, flash, slot or firmware change.
The attached-jig recovery capture closed cleanly at240.225s after submission
(total reader lifetime291.329s including preboot), with1003452 raw bytes, zero
reader errors and zero serial bytes written. Selected later bytes show watchdog
handoff expiry, two LK welcome markers and stock6.1.177; no captured Kernel panic
marker. This is a partial byte-ordered trace, not full reset-count/timing proof.
GrapheneOS2026102101/B was verified over ADB at2026-10-27T23:04:31Z, boot complete,
with the same bootloader/radio; reasonswatchdog,apc,early/watchdog. The owner
reported GrapheneOS unlocked. No host ADB reset was needed after the candidate;
preparation had required one server reset and a passthrough cable reconnection.

This proves one matched PMIC read under the boot handoff. It does not qualify a
reusable ACPM provider, rail voltage/enable state, IRQ ownership or USB networking.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-id-56/.
Next read/decode S2MPG14 LDO19/9/8 control state for USB/repeater before rail
writes: pinned PMIC bank1 registers0x3d/0x33/0x32, respectively. Then qualify HSI0,
repeater1.8V/RESETB and PHY/glue/DWC3/DMA-IOMMU. The stage39 external ALV/genpd model remains
specific to its retained-owner prototype, not an invented early-boot gate.
Production pin/config/lock remain unchanged; sustained Mobile NixOS and RNDIS
are still development targets.

Next: [fixed USB-rail control reads57](pmic-rails.md).
