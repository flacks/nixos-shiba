# Packaged ACPM routing — 2026-10-27

Stage50 establishes the owner encoding in the saved bootloader package and
correlates it with the two hardware inventories. AP channel 3 routes to plugin
table slot 4 (`dvfs`); channels 5/6 route to slot 2 (`fvp`). This identifies the
packaged firmware destination, not the AP receive consumer or message protocol.
No kernel, phone state or production profile is changed.

| AP channel | Saved owner | Firmware table slot | Observed name | Remaining receive question |
| --- | --- | --- | --- | --- |
| 3 | 0x10 | 4 | dvfs | Zero-size buffer; control handshake and AP action |
| 5 | 0x4 | 2 | fvp | Zero-size buffer with real offsets; lifecycle and AP action |
| 6 | 0x4 | 2 | fvp | 16-byte buffer; payload, producer and AP action |

The known associations also agree: PMIC channel2→slot3/mfd, SLC11→slot1/slc,
firmware logs12→slot0/framework, AoC13→slot5/fullswpmu, thermal15→slot6/tmu.
These are static destination associations. They do not prove that a corresponding
AP consumer is currently registered or that a channel can be ignored.

## Binary evidence

The signed GrapheneOS 2026100601 package's bootloader bundle is byte-identical
to the bundle recorded for 2026102101:

`bootloader-shiba-ripcurrent-17.0-15681527.img`, 18,663,032 bytes, SHA256
`09fb2088639bc034dcd20df38f8f51fe57124900f9bd765ca8dcce708dcdc7ef`.

File offset `0x31400` is a correlated layout origin inside the FBPK bl2 entry.
It aligns the eight plugin records at relative `0x8e00`, their names, and the
channel table at `0x9224` with captures49/33. Nine relevant constant words per
AP descriptor agree: ID, field, owner, type, queue/message size, credit, mailbox
address and polling flag. Runtime-populated pointers are not compared as equal.
This is not an independently established embedded-image boundary or load map.
The packaged framework header at relative `0xa000` is zero; initialization has
not been executed. Matching metadata and a matching bootloader version do not
prove the complete bytes of installed, running ACPM firmware.

Relative Thumb instruction ranges:

- `0x7124..0x7173`: route selector, with literal at `0x7174`. Scans 41
  descriptors in table order at 72-byte stride. It compares mailbox addresses,
  tests `(field & status) << 2`, and compares the entire owner word with
  `1 << slot` for slots 0..7. It writes the selected descriptor index and
  returns the slot. No-match preserves the output sentinel and returns zero.
  An invalid/multibit/out-of-range owner also returns zero, but writes the
  descriptor index. Zero alone must never qualify a framework association.
- `0x8588..0x85bf`, literals through `0x85d7`: the real mailbox-address selector,
  called by the router. The host replay executes it without substituting hooks.
- Caller `0x79e4..0x79f1`: multiplies the return value by 48, adds the framework
  plugin-table pointer, then reads attached at offset32. The selection uses a
  **table slot**, not a lookup by `plugin.id`. The observed IDs happen to equal
  their slots in this cohort.
- Caller `0x7a76..0x7a90`: for interrupt selector1, filters the first16 descriptor
  bits to TYPE_BUFFER before routing. Queue rows that the isolated router can
  select are not thereby delivered through this caller path. Channels3/5/6 are
  buffers and survive that filter. This is not complete IRQ-delivery proof.

## Reproduce

```sh
nix develop .#firmware-analysis
python3 -B tools/acpm_firmware_routing.py /path/to/qualified/bootloader.img
python3 -B tests/acpm-firmware-routing.py /path/to/qualified/bootloader.img
```

The optional analysis shell supplies Unicorn and Capstone from the existing
locked nixpkgs input. It does not build or boot a kernel. Firmware remains
outside Git. The tool accepts only the exact bundle size/hash and pinned
descriptor/inventory fixtures. All sixteen AP routing cases execute unchanged
packaged Thumb instructions in modeled RAM. Only the two isolated routines may
execute; no MMIO range is mapped, and an instruction/time budget bounds replay.
The report always leaves activation, installed-binary match, IRQ delivery and
live-consumer qualification false.

Host controls cover all 256 low-byte owner values plus bits8..31, 120 pairs of
pending AP bits, empty/high-bit status, provenance relabelling, observed plugin
changes and bundle corruption/truncation/extension. Invalid owners demonstrate
the firmware's fallback behavior; the report rejects them as owner evidence.
An independent replay also exercises the actual caller filter and index
instructions. Its caller model explicitly seeds the observed `0x8e00` pointer
into the otherwise-zero header, with explicit register inputs. It does not run
framework initialization or the complete interrupt path.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-routing-50/`;
binary provenance: `artifacts/bootloader-contract/source.json` and the current
GrapheneOS package manifest. The fixtures name their respective captured windows.

## Next driver boundary

Trace the dvfs/fvp notification producers and callback dispatch against AP-side
consumers. Destination ownership alone does not define acknowledgement, buffer
copying, coalescing, version checks, deferred work or teardown. In particular,
the zero-size rows do not permit queue-index access or offset1 dereferences.
Keep the existing classifier's unresolved-consumer result for3/5/6 and leave the
restricted/aggregate profile inactive until those contracts are established.

Firmware quiescence, coherent SRAM visibility versus W1C, receive IRQ/mask
authority and sustained APM clock/power holds remain separate prerequisites.
The subsequent PMIC/repeater/PHY/DWC3 work is still needed for USB2/RNDIS.
Future recovery captures keep the jig attached, per the owner correction.

Previous: [hardware firmware inventory](acpm-inventory.md).
Next: [producer footprints and conditions](acpm-firmware-producers.md).
