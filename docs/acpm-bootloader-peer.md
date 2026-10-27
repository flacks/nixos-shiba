# Packaged EL3 ACPM handshake — 2026-10-27

Stage53 identifies a packaged channel 3 peer: BL31 constructs `0xabcd1234`,
writes the AP mailbox magic word, rings bit 3, then waits for the response and
magic clear. Its caller is a platform power-transition finish callback, including
a path after `WFI`. This is stronger than the earlier literal search: the missing
constant is assembled by MOV/MOVK instructions.

The sequence also exposes another firmware user of the AP pending-clear
register. Linux ownership cannot be inferred solely from its own IRQ handlers.
No receive profile is activated by this source analysis.

## Exact byte and control-flow boundary

The pinned bootloader bundle remains SHA256
`09fb2088639bc034dcd20df38f8f51fe57124900f9bd765ca8dcce708dcdc7ef`.
Its FBPK BL31 entry is at file offset 2,470,912, length 114,688. Addresses below
are relative to that entry, not a complete installed-image load map.

BL31 fragment `0xacc8..0xad27` performs these actual u32 accesses in order:

| Action | AP address | Value/condition |
| --- | --- | --- |
| Initial control write | 0x15040040 | 0 |
| Control read/modify/write | 0x100d0100 | old value OR 1 |
| AP INTCR0 pending clear | 0x15110024 | **0xffff**, all low 16 bits |
| Magic request write | 0x1511008c | 0xabcd1234 |
| APM INTGR1 request | 0x15110040 | 8 |
| AP INTSR0 poll | 0x1511002c | must equal **exactly 8** |
| AP INTCR0 acknowledgement | 0x15110024 | 8 |
| Magic poll | 0x1511008c | must become 0 |

The status register is raw INTSR0, not masked status. A value such as 9 or 0x28
contains bit 3 but does not satisfy the equality test. Neither BL31 poll has a
counter or timeout in this fragment. No explicit DSB/DMB occurs here. The replay
stops at `0xad28`, before subsequent clock/power operations; their effects are
outside this checkpoint. Register names agree with the pinned related mailbox
header, while the addresses and access values come from the instructions.

Caller `0xbf18` calls this routine at `0xc0ec` only along its input-state byte 2
nonzero branch. Its pointer appears at table `0x164a0` plus offset `0x40`, with
packaged value `0xbff8af18`. Setup `0xc260` publishes the table through its output,
and caller `0xdcc4` registers it in a global used by the consumers. Calls at
`0xd010` and `0xd198` use table offset `0x40`; the latter follows a call through
`+0x28`, `WFI` at `0xd168`, and state reconstruction. This grounds a finish/
resumption path. It does not name a specific public PSCI operation, prove every
suspend/resume uses it, or establish the live caller state. Matching pointer/file
relationships are not proof of complete relocation or installed binary identity.

## Relation to the saved ACPM producer

[Producer51](acpm-firmware-producers.md) already established that the packaged
dvfs handler reads `0xa510008c`, gates on `0xabcd1234`, performs four control calls,
then clears the magic and publishes bit 3 through its mailbox helper. The BL31
sequence supplies the corresponding request/wait pattern through the AP mailbox
view. Its magic value, bit and completion conditions match that packaged handler.
This correspondence does not execute the four control calls, establish physical
address alias/coherence behavior, or prove a complete live transaction.

There is also a separate startup-ready observation. In the FBPK BL2 entry
(offset 78,848, length 536,576), fragment `0x17fbc..0x17fe7` constructs
`0x1234abcd` and polls the same AP magic word. It initializes a countdown to
10,000,000, decrements after nonmatches and exits on a match or zero. This matches
the reverse magic written by the packaged dvfs initialization tail. The number
is an iteration count, not a wall-clock timeout. The replay stops before the
following helper calls and does not run the entire timeout or boot path.

Channel 3 therefore has a concrete packaged firmware peer, distinct from an
ordinary Linux payload callback. Channels 5/6 still lack a qualified AP consumer;
this pass does not classify them as unused.

## Replay and driver implications

```sh
nix develop .#firmware-analysis
python3 -B tools/acpm_bootloader_peer.py /path/to/qualified/bootloader.img
python3 -B tests/acpm-bootloader-peer.py /path/to/qualified/bootloader.img
```

The tool retains full bundle/captured-fixture identity gates. It executes actual
AArch64 instructions with synthetic register storage and scripted read values.
Those scripts inject status and magic changes; no ACPM handler, firmware control
call, physical mailbox or power transition is executed. Code/data guards reject
unexpected accesses. The 256-instruction/host-time budgets are emulator bounds,
not firmware timeouts or evidence of hardware recovery. A replay that reaches
its end establishes effects under those inputs, not guaranteed progress.

Five host tests cover ordered writes, exact-status rejection, a separate magic
stall, BL2 ready matching/countdown, 36 control-register seeds, malformed schedules
and instruction mutations that attempt forbidden register/code accesses.
Independent instruction replay covers twelve BL31 cases, and the callback-table
registration/consumer trace is preserved alongside it.

The initial `0xffff` W1C is an additional ownership boundary for future mailbox
suspend/resume support. It can clear low-16 pending sources; we have not proven
concurrent Linux traffic, quiescence, delivery or which other bits are live at
that instant. Do not copy this bootloader-wide clear into our runtime policy.
The present RAM profile explicitly disables CONFIG_SUSPEND. That alone does not
prove absence of every firmware power-transition entry.

Next, incorporate this EL3 boundary into the transport power/lifetime design:
identify the applicable power-state paths, define request quiescence and state
revalidation around them, and keep deeper power transitions disabled until that
contract is established. Channel 5/6 receive policy, reset fencing, SRAM visibility,
IRQ/mask authority and sustained APM holds remain separate work before PMIC and
USB2/repeater/PHY/DWC3 activation. This checkpoint changes neither kernel nor phone.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-bootloader-peer-53/`.
Firmware/disassembly remain outside Git. Future UART recovery captures keep the jig attached.

Next: [retained APM power exclusions and corrected boot envelope](apm-power-exclusions.md).
