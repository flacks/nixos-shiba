# Resident ACPM descriptor capture

Stage32 adds the default-off `SHIBA_ACPM_SNAPSHOT` diagnostic in kernel commit
cafbe98af50815b620567d7f25b038e740237339. It observes the firmware's resident
AP channel table so the next Zuma transport profile can use measured channel
IDs, flags and geometry. It does not enable the ACPM protocol or mailbox.

The diagnostic requires the exact `google,ZUMA SHIBA` root, enabled
`/acpm_ipc` node with `google,gs-acpm-ipc`, initdata offset 0xa000 and the
stock SRAM resource 0x15700000/0x58000. It reserves and maps only that SRAM
resource. Kconfig excludes protocol/mailbox support and sleep, and requires
the bounded watchdog handoff used by our RAM trials.

Each observation reads the table offset and AP count from the 28-byte
framework header, rejects counts above 16, and validates the aligned
count-times-72-byte table span before descriptor reads. It reads all 18 words
per descriptor and rechecks both header words afterward. Two observations
are separated by 100 ms. Both are captured before any diagnostic console
output, then SRAM is unmapped/released before printing. The bound is 584
32-bit reads and 99 lines. It never follows queue or indirect offsets.

The firmware-provided table can still alias other bounded SRAM contents.
Matching header rereads cannot rule out descriptor changes or ABA. Stock DT
and vendor mapping behavior do not prove current power/accessibility or
firmware ownership. A zero-channel complete capture is valid evidence of
what was observed, not a usable PMIC transport.

The host decoder labels words using the pinned soc/gs
057ab18a9cc0e318538b419eafc565a7fbe1d320 ABI: ID; mailbox field and
late-init/SACPM flags; signed owner; queue type; firmware RX pointers/base;
indirect location/base/size; firmware TX pointers/base; queue length,
element size, credit, alternate mailbox and polling flag. Firmware RX/TX
directions are opposite the AP perspective. Decoder acceptance establishes
framing, not semantic eligibility for transport activation.

Run:

```sh
python3 tests/acpm-snapshot.py /path/to/linux
python3 tests/acpm-descriptors.py
```

The first executes the complete actual diagnostic C with mocked DT,
allocation, resource reservation, MMIO, time and logging under UBSan and
`-Werror`: 298 cases, including 240 wide arithmetic-oracle cases. It checks
exact reads, failure cleanup, header changes, post-release output and no
unexpected writes. The decoder tests reject malformed, duplicate, missing
or out-of-range chunks, short observation intervals and completion/count
disagreement; differing complete observations remain reportable.

The separate RAM initramfs emits only its release/trial marker and heartbeat.
It mounts devtmpfs, proc and sysfs. The trial disables the previous HSI0
snapshot, repeater revision transaction, normal I2C transfers, ACPM protocol,
mailbox, block storage, GPU, modules and `/dev/mem`. It retains the empty
USI11 adapter and inherited clock provider. The watchdog handoff's bounded
CL0 count reloads remain separate from the read-only SRAM diagnostic.

Native pyrocene qualification passes with the persistent /var/cache/ccache
compiler wrapper checked before building and max-jobs0. All 92 requested
settings and all 96,103 source entries match the reviewed commit, including
modes and symlinks. The new AArch64 object is 6,296 bytes and was compiled
with its own -Werror flag, verified in the returned command file; the full
Image links successfully. This does not claim a global -Werror build.
Image: 6,993,928 bytes, SHA256
6ba77137cd3197098bd629b0e772087a7c4e7776d087de9676d8069651226657.
Derivation: /nix/store/ihq2zpl0gf5hal3cm714m22riyi63xdr-shiba-acpm-snapshot-kernel-7.3-rc7.drv.

The 5,730,304-byte legacy-v2/LZ4 RAM image preserves the complete qualified
four-DTB stock bundle and uses a minimal static BusyBox initramfs. AOSP
unpacking and separate raw header, extent, decompression, archive and
address-disjointness validation pass. Candidate SHA256:
9597c018457bcc78f40c32356aeafe3c9c328fdd07f5d54ba2abd0035762b0e3.
Kernel release is 7.3.0-rc7-shiba-acpmmeta1. Descriptor execution is observed below; full-trial acceptance remains false.

The initial build stopped before C compilation because Kconfig omitted two
disabled dependent options. The artifact-only request list was corrected
from 94 to 92; final validators reject any enabled assignment for either.
The failed build/configuration is preserved. Independent host-tool review
also caught loose marker matches, partial-tail acceptance and unchecked
watchdog numeric fields; regression RED preceded their correction. Complete
record matching, pending partial tails and bounded failure handling now
guard capture acceptance.

One stage32 RAM boot captured the descriptor evidence: table 0x9224,
16 channels at 705/808 ms, all 288 descriptor words per observation
identical between the two observations. IDs match indices 0..15; mailbox
fields are 1 shifted by ID. Queue-type channels are 0,1,2,4,9,10; the remaining
channels are buffers. Channel14 selects SACPM. All reported mailbox addresses
are 0xa5100000 in the firmware view; this is not an AP MMIO address to map
blindly. PMIC channel2 reports qlen5 and element size16 bytes.

| Queue ID | Queue entries | Element bytes | Polling |
| --- | --- | --- | --- |
| 0 | 15 | 16 | 1 |
| 1 | 3 | 16 | 1 |
| 2 | 5 | 16 | 1 |
| 4 | 3 | 16 | 1 |
| 9 | 7 | 16 | 1 |
| 10 | 7 | 32 | 1 |

The full trial remains **accepted=false**. Descriptor framing, release epoch
and watchdog arm/feed pass, but no init marker/heartbeat reached UART before
the 35-second stop. No captured panic/reset; the log reaches the kernel's
Run /init announcement and warns that the initial console cannot open.
That announcement precedes kernel_execve and does not prove init execution.
The new console-only init targets /dev/console; the qualified prior init uses
/dev/kmsg, which reaches earlycon. Source supports an unavailable console
returning ENODEV, rather than proving a blocked open or PID1 liveness.
Keep the exact image, capture and observer unchanged. Next image must use
the qualified kmsg sink and a parser that accepts its timestamped records.

Owner was told to detach on the stop cue and use physical Fastboot/Start
with the jig detached. ADB at 2026-10-26T17:18:30Z verifies GrapheneOS
2026102101/B, boot complete, unchanged bootloader/radio and latest watchdog
reset. Owner reports the phone unlocked. The recovery sequence was off UART;
reset count and physical detach timing were not independently observed.
The read-only pre-entry baseline is GrapheneOS 2026102101/B with expected
bootloader/radio. The one ADB entry timed out; subsequent read-only
inspection found Fastboot and all exact gates passed. There was one entry
and one successful fastboot RAM-boot submission, with no mutation retry.

For future captures, close serial terminals and attach both jig sockets
only after GrapheneOS is fully booted/unlocked. Start a 45-second timer on
TEMPORARY BOOT STARTING; detach on DISCONNECT NOW or timer expiry.
Keep the jig detached through physical Fastboot/Start return and reconnect
only at the actual unlocked GrapheneOS lock/home screen. Automatic return
remains unqualified.

Next, turn the observed identity/type/flags into a fail-closed Zuma profile,
including buffer/SACPM/alternate mailbox policy, and assess queue-span
ownership/overlap against the pinned vendor. Observed ID/index correspondence
is scoped to this firmware cohort. Real mailbox pclk and IRQ-mask ownership, explicit child policy,
sequence reuse/uncertain completion and board power owners remain gates.
S2MPG14/HSI0 domain and upstream clocks, repeater supplies/RESETB and combined
PHY/glue/core plus DMA/IOMMU/security still precede USB2/RNDIS.

Production kernel pin, config, lock and build recipes remain unchanged.
Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-descriptors-32/`.

Follow-up: [stage33 init logging repair](acpm-init.md) qualifies kmsg output
and full bounded capture acceptance on the same kernel. The stage32 result
above stays incomplete.
