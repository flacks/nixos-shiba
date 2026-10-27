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

Native qualification: pyrocene, aarch64, persistent /var/cache/ccache and zero
local jobs. All93 settings survive normalization. The returned observer C is
exact; its actual cached compiler command includes -Werror. Its AArch64 object
and full Image/vmlinux link pass. Cache hits were not measured. Production pin,
config, lock, recipes and derivation are unchanged.

Kernel commit: fb41381dacbe61e610ee3c7a93b403c3ba50f246.
Standalone source/tests: 33d42b0f4734de3398cd69a6009fa9841d5d0993.
Native derivation: /nix/store/idj9wsmgs32cyfpv2linwkcr9is07ca3-shiba-acpm-inventory-kernel-7.3-rc7.drv.
Native output/GC root: /nix/store/aa4zjh6a69hqf4nkxbcshnzg6h6r09yx-shiba-acpm-inventory-kernel-7.3-rc7 via artifacts/mainline-acpm-inventory-49/kernel.
Raw Image: 6993928bytes, SHA256 21277a48ee1422982e421dfe173f2f493a359c9b1d0740071b60075073f9596c.

Prepared RAM candidate: 5734400bytes, SHA256
1d207b32fa49de83f6ac2aa1b09217c995a82f44585b8067a15c56f5c2e53a7b, release 7.3.0-rc7-shiba-acpminv1.
Legacy-v2/LZ4/gzip package, unmodified four-DTB stock bundle, init/heartbeat only.
Raw header, extents, decompression, cpio, kernel/ramdisk address separation,
native identities and unchanged DT bytes are verified. Independent source,
candidate and capture-helper reviews have no remaining findings.

The capture assessor checks exact producer framing/order, names, ABI gates,
directory linkage and read counts, plus kernel/init/watchdog/heartbeat identity.
Adversarial cases, watcher closure/deadline and freezer-error tests pass. The
reviewed no-TX collector is bound in session evidence. These are host checks.
No ADB/fastboot/serial action or current phone-state probe was performed.
One fresh digest-bound RAM trial still requires owner approval/readiness.
Selecting watchdog handoff does not prove a feed preceded the inventory reads;
the runtime checker requires a valid feed and later heartbeat for acceptance.
The physical Pixel-facing plug must detach on the host cue or45s fallback,
remain detached for physical Fastboot/Start, and return only after actual
GrapheneOS boot/unlock. Host collection stops by35s; that is not a reset deadline.

Correction to stage48: PMIC channel2 has owner0x8; channels5/6 share owner0x4.
The previous common-owner comparison with PMIC2 was wrong. Classifier behavior
and the decision to leave IDs3/5/6 unqualified are unchanged.
