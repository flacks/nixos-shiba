# Packaged ACPM producer footprints — 2026-10-27

Stage51 distinguishes three producer forms behind channels3/5/6. The pinned
packaged code can publish eight bytes on channel5 despite its advertised length
of zero. A generic zero-length AP copy would miss those words. Keep these
channels consumer-unqualified; destination and write-footprint evidence alone
does not define their AP handling or authorize accessing their buffers.

| Channel | Advertised bytes | Isolated packaged producer | Payload stores | Publish value |
| --- | --- | --- | --- | --- |
| 3 / dvfs | 0 | Control-completion tail after a magic-gated handler | None | 0x8 |
| 5 / fvp | 0 | Conditional extra output from a non-AP response path | Two words / 8 bytes | 0x20 |
| 6 / fvp | 16 | AP response-format tail plus separate publish helper | Four words / 16 bytes | 0x40 |

These are host instruction replays, not new hardware observations. The kernel,
production profile and phone state are unchanged.

## Evidence and conditions

The bundle identity and correlated file-layout origin are inherited from
[routing50](acpm-firmware-routing.md): SHA256
`09fb2088639bc034dcd20df38f8f51fe57124900f9bd765ca8dcce708dcdc7ef`,
relative origin0x31400. Framework headers/globals in the package are not runtime
initialized. This remains correlation with captures33/49, not complete installed
firmware identity or a proven embedded-image load contract.

The plugin initialization prefixes register dvfs operations0x2a56c/global0x2d088
and fvp operations0x2bbb0/global0x2db88. Their packaged IPC entry pointers are
0x18221 and0x1e369 respectively. The actual callback table at0x9dd0 supplies
destination helper0x78fd at+8 and publish helper0x7721 at+0xc. Those offsets differ
from the related vendor common.h layout; do not derive this binary's callback
ABI from that header alone.

DVFS entry0x18220 reads the modeled mailbox word at0xa510008c. Only
`0xabcd1234` reaches its four control calls; other tested values return quietly.
The first call boundary is0x18234 with arguments(1,2), followed in the source by
(6,6), (5,5), (10,14). Their hardware effects are not replayed. The completion
fragment0x18250..0x18262 clears that word, then calls the actual publish helper
for channel3 without writing payload or queue indices. The separate initialization
tail writes `0x1234abcd`, a different value. Peer-side handshake behavior remains
to be established; this is not a passive zero-size-event classification.

FVP's selected bank comes from helper0x729c. Supported bit positions from the
actual0x8588 address selector are0,1,2,3,4,26, with AP=0. At0x1e4de, AP responses
branch to0x1e5a0 and bypass the extra-channel5 test. Non-AP responses can reach
0x1e4f2, where the already-extracted low16 bits of request word0 must be zero
to enter0x1e5ba. This field is not assumed to be a known opcode or clock domain.

The extra5 tail0x1e5ba..0x1e5de gets the channel5 TX destination, writes a combined
register value and the word from0x2db94, then publishes channel5. Its source
values are explicit model inputs; their frequency/policy meaning is unqualified.
This conditional output is not sent on every AP response.

The AP format tail0x1e5a0..0x1e5b2 writes four words. The model obtains channel6's
destination first, replays the tail with explicit register/stack inputs, then
invokes publish separately. It omits logging and the intervening handler logic.
This proves the selected fragments' write footprint, not a complete response
transaction, trigger, timing or lifetime contract.

For the selected non-SACPM TYPE_BUFFER paths, destination helper0x78fc returns
the descriptor TX base without writing an index result. Publish0x7720 ignores
the supplied index, executes an actual DSB instruction, then writes the descriptor
field with its high two bits removed to mailbox+0x20. Neither helper uses the
queue-index objects or enforces advertised message length as a store bound.
An observed emulator DSB is not proof of hardware coherence or interrupt delivery.

## Reproduce and limits

```sh
nix develop .#firmware-analysis
python3 -B tools/acpm_firmware_producers.py /path/to/qualified/bootloader.img
python3 -B tests/acpm-firmware-producers.py /path/to/qualified/bootloader.img
```

The tool retains the full bundle and captured-fixture identity checks from50.
All modeled writes go to emulator RAM/register storage; no host/device MMIO is
mapped or accessed. Runtime substitutions include the channel-table pointer,
plugin callback/global pointers, a synthetic TX payload, forbidden queue-index
sentinels, command/stack values and the magic word. Initialization and full
handlers are not executed. Code/access guards and step/time budgets bound each
fragment. Queue/SACPM paths and unexpected destinations abort instead of being
silently modeled.

Seven producer tests pass, including exact store bytes/doorbell ordering,
four magic values,18 bank/request-field predicates, unchanged arbitrary index
outputs, high flag removal and negative access controls. A NOP mutation first
exposed a barrier-observer error: the observer labeled the known PC without
checking the instruction. It now requires the actual pinned DSB bytes. The six
retained routing tests and eight classifier tests also pass. These checks do
not broaden the classifier or activate a board profile.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-notifications-51/`;
`producer-result.json`, `host-result.json` and independent review harnesses.

## Next driver work

Trace peer-side handshake/request producers and the meaning of channel5's two
words before defining its AP consumer. Reconcile firmware fixed stores with
AP APIs that copy zero advertised bytes. A future board profile needs explicit
per-source payload/lifecycle rules, not a global zero-length exception. Preserve
unresolved-consumer classification and the existing inactive transport profile.
Firmware visibility/W1C/mask ownership, reset fencing and sustained APM holds
remain separate requirements before PMIC and USB2/repeater/PHY/DWC3 activation.
Future UART recovery captures keep the jig attached.

Next: [FVP state and AP request boundary](acpm-fvp-state.md).
