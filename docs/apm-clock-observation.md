# CMU_APM mailbox ownership boundary

Stage37 adds a default-off bounded CMU_APM configuration observer. It prepares
evidence for a real mailbox PCLK implementation; it supplies no clock, domain
or IRQ owner and leaves ACPM activation blocked.

The stock Shiba clock node describes CMU_TOP at 0x26040000/0x8000. Google CAL
separately maps CMU_APM at 0x15400000/0x8000. Treating the TOP DT range as APM,
or borrowing a GS101 register layout, would target the wrong controls. The
pinned Zuma node/SFR tables give this route:

    OSCCLK_APM / APM_FUNCSRC / PAD_CLK_APM / OSCCLK_APM
        -> APM_FUNC mux -> FUNC gate -> NOC divider -> mailbox PCLK gate
    APM_FUNCSRC selects PLL_ALV /2, /4, /16, /8 inputs

| APM offset | Register | Fields |
| --- | --- | --- |
| 0x0800 | Controller option | power management bit29, automatic clock gating bit28 |
| 0x1000 | FUNC mux | select1:0, busy16, automatic gating bit28 |
| 0x1004 | FUNCSRC mux | select1:0, busy16, automatic gating bit28 |
| 0x1808 | NOC divider | ratio2:0 plus one, busy16, automatic gating bit28 |
| 0x20d4 | FUNC gate | CG_VAL bit21, MANUAL bit20, automatic gating bit28 |
| 0x211c | MAILBOX_APM_AP PCLK gate | CG_VAL bit21, MANUAL bit20, automatic gating bit28 |
| 0x30c8 | MAILBOX_APM_AP QCH | enable0, request1, ignore-force-PM2 |

The vendor AP clock driver registers only the two APM muxes in its APM HWACG
list; it does not expose the mailbox gate. Its IPC probe requests neither a
clock nor runtime-PM hold. That is a handoff dependency, not evidence that
Linux can omit these dependencies. The pinned local-domain sequence table
has no APM sequence; this absence does not prove an always-on domain or an
AP-owned power guarantee. The system-power table explicitly saves/restores
the FUNC/FUNCSRC muxes, NOC divider, mailbox QCH and controller option;
system sleep
therefore also needs an ownership contract, rather than treating APM as
untouchable or invariant. It remains disabled in this diagnostic.

Vendor FIXEDRATE inputs list OSCCLK_APM 26 MHz, PAD 100 MHz and APM PLL_ALV
branches 400/200/50/100 MHz. The separately named TOP PLL_ALV constants are
787 MHz and /2=393 MHz, so they must not be substituted by name. These are
nominal source constants, not measured rates or physical lifetime holds.
Gate interpretation also depends on mode: CAL reads CG_VAL under MANUAL,
and inverted automatic-gating policy otherwise. QCH enable1 delegates the
request path to the handshake; enable0 lets software request it. Observing
these controls does not establish an enabled clock edge or ownership.

The vendor IPC owner writes the polling mask during channel initialization
and changes individual mask bits through acpm_ipc_set_ch_mode. It always
installs an IRQF_ONESHOT threaded handler: the hard handler clears pending
nonpolling channels and the thread dequeues them. A polling PMIC queue does
not remove this asynchronous-channel responsibility. The signed stock DT
contains interrupt cells 0,0x50,4,0; these are a DT interrupt specifier, not a
Linux IRQ number. Current mainline Exynos mailbox code does not install that
receive handler. Stage35's table-derived 0x4797 is still not an INTMR readback
or permission to program the mask. Stage36's source message-lifetime fix
remains intact; it does not solve this ownership boundary.

The diagnostic validates exact stock Shiba machine, TOP resource and ACPM
mailbox resource identities, then claims/maps only the pinned CAL CMU_APM
range. It reads the seven registers twice, 100 ms apart, unmaps/releases, then
prints both observations and whether they differ. No mailbox, SRAM or PMU
mapping; no IRQ request/clear/mask, queue access, clock registration or writes.
It does not fetch rates from the nominal constants. CMU access relies on the
stock AP-readable boot handoff; source layout alone is not runtime access or
power qualification. Sequential reads are not a coherent snapshot. Equal
samples do not exclude changes between observations or prove a lifetime hold.

SHIBA_APM_CLOCK_SNAPSHOT has no default and requires watchdog handoff, no
system sleep, and both ACPM protocol and mailbox support disabled. This is a
small observer for a separately prepared future RAM trial. No production
pin/config/lock/recipe changes or boot image are included here.

The source-extracted host replay passes 26 UBSan cases for exact MMIO allowlist,
DT and resource failures, changed observations, cleanup and printing after
release. A no-op feature stub compiles then fails the expected-read assertion.
Independent review adds 64 patterned output checks and changed completion,
and rejects five compiled mutants. OF/MMIO/time are modeled; no hardware
value or physical access is qualified.

    python3 tests/apm-clock-snapshot.py /path/to/linux

Kernel source: 3078b5347eacb89922411d2ed58dc4ca15e210b9.

Native pyrocene qualification passes with -Werror. All 98 explicitly requested
settings survive Kconfig, and a supplemental check requires the APM observer
enabled with MAILBOX, EXYNOS_ACPM_PROTOCOL and EXYNOS_MBOX disabled or absent.
The first attempt stopped before compilation because the strict checker
rejected two invisible child symbols as absent; its logs/configuration are
preserved in native-attempt1. The production checker is unchanged.

Returned C/Kconfig/Makefile bytes match the reviewed source. Actual compiler
commands use persistent /var/cache/ccache with explicit pyrocene and local
jobs0. Cache-hit counts were not measured. The object is little-endian
AArch64 ET_REL, 5664 bytes, SHA256
ed56a7af1e4b380532a0abdcc9c7e0c288cf183daee6310a4ed5d678af84fe39.
One built-in object only; no module link/MODPOST, Image or hardware proof.

Next: freeze a separate capture image and coordinate a new owner-attended RAM
trial. Use its raw FUNC/FUNCSRC/divider/gate/QCH policy to choose a supported
handoff route, then establish real selected inputs, rate/domain lifetime and
IRQ/firmware-mask ownership. A fixed-rate alias, dummy domain, forced gate or
blanket IRQ mask would leave the same missing contracts. PMIC/HSI0/repeater
and the combined USB2 PHY/glue/DWC3 plus DMA/IOMMU/security path still precede
RNDIS. Stage33 remains the latest hardware capture and its later recovery
restarts/panic report remain off-UART and unattributed.

Primary source: Google soc/gs 057ab18a9cc0e318538b419eafc565a7fbe1d320,
paths and SHA256 in sources.json; fields/parents/nominal rates in
ownership-audit.json. Signed stock DT cohort is the existing
artifacts/early-boot/shiba-b0-b1-ipop-mp1.dtb, not a fresh device readback.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-mailbox-apm-ownership-37/.
