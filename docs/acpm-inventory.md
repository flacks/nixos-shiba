# Firmware metadata inventory — 2026-10-27

Stage49 adds a default-off read-only Shiba diagnostic for firmware-claimed plugin
names and named-buffer directories. Its purpose is to identify the missing
consumers behind ACPM IDs3/5/6 and locate separate state such as GOV_DBG. Source
and modeled-SRAM results do not establish the running firmware's ABI or ownership.

The independent `SHIBA_ACPM_INVENTORY` option leaves the qualified descriptor
snapshot intact and excludes running alongside it. It requires the exact Shiba
machine, stock `/acpm_ipc` compatible/initdata/resource, the bounded watchdog
experiment, no sleep and no mailbox/ACPM protocol driver. It reserves SRAM once,
takes two observations100ms apart, then unmaps and releases before printing.
No firmware write, payload dereference, queue operation, IRQ, PMIC, clock or
power operation is added. Existing watchdog behavior is unchanged.

The interpreted layout is Google soc/gs
057ab18a9cc0e318538b419eafc565a7fbe1d320,
`drivers/soc/google/acpm/fw_header/{framework,common}.h` with
CONFIG_GS_ACPM_MODULE: firmware offsets are u32, never host pointers.

| Object | Relevant byte layout |
| --- | --- |
| Framework at0xa000 | Plugin table0, plugin count4 |
| Plugin48bytes | ID0, operations12, attached32, stay-attached40, name pointer44 |
| Operations | build_version terminator63, major64, minor65, buffer-list head68 |
| Buffer24bytes | Size0, opaque payload address4, next8, fixed12-byte name12 |

Caps per observation:16 plugins,32 globally distinct buffer nodes,32 bytes per
NUL-terminated plugin name,1536 aligned word reads. A maximum successful graph
uses1156 reads including revalidation. Strings may be unaligned; the collector
extracts their bytes from aligned readl values and never adds byte-width MMIO.
Plugin names must terminate within32 bytes. Buffer names are fixed-width and
may occupy all12 bytes. Names are printed as hex, preventing control characters
from injecting console records. Their addresses and all buffer addresses/sizes
remain observations, never permission to access payloads.

All complete spans are checked using division/subtraction before reads. Nonzero
counts require a nonzero, aligned table. Detached/absent operations remain
opaque. The buffer-list word is read only after the last version byte is zero
and major>=1. A global node cap plus duplicate detection bounds list traversal;
shared-node aliases are conservatively rejected like cycles. No retries or
state repairs occur after invalid bounds, excessive work or an observed change.

The collector rechecks the captured plugin records, names, operations metadata,
buffer nodes and root header. It follows captured offsets during verification,
not replacement pointers. This can detect changes; it cannot prove a coherent
snapshot, catch every ABA change, establish firmware lifetime, or prove that
an in-range claimed object is metadata rather than an alias. Two individually
successful observations can also differ. Numeric caps bound work, not wall time,
firmware read accessibility or sustained power ownership.

Host tests execute actual collector C under UBSan with modeled SRAM, time and
resource APIs. They cover span arithmetic/read budgets,128 string alignments
and lengths, unterminated/end-of-SRAM names, maximum graphs, duplicate/cyclic
lists, hostile opaque payload pointers, unsupported ABI gates, controlled
metadata changes, and the real init/resource cleanup path including13 failures.
Six behavioral RED/GREEN controls are saved. Native compilation and hardware
qualification are recorded separately; this source does not select an ACPM
protocol profile or solve notification delivery.

```sh
python3 -B tests/acpm-inventory.py /path/to/linux --output-dir /tmp/shiba-inventory-new
python3 -B tests/acpm-inventory.py /path/to/linux --lifetime --output-dir /tmp/shiba-inventory-lifetime-new
```

Output directories must be new. Modeled checks do not prove real MMIO/IRQ or
firmware behavior. The production kernel pin/config/lock remain separate from
any temporary native candidate. A future RAM trial needs its own qualified
image and owner coordination; no device action is authorized by source review.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-inventory-49/`.
Previous: [asynchronous consumer map](acpm-async-map.md).
