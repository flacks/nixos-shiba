# FVP state and AP request boundary — 2026-10-27

Stage52 identifies the second channel 5 word as **record 0, word 2** of the
packaged FVP state table. It is an input slot, not the reducer's maximum or
clamped output. Current saved GrapheneOS DT payloads contain no literal channel
3/5/6 client binding. This narrows the search without establishing a receive
contract or permitting transport activation.

## Exact packaged state operations

The state base is relative `0x2db8c`; the reducer accepts indices 0..19 at a
nine-u32-word stride.
The same pinned bundle and correlated origin from [producer51](acpm-firmware-producers.md)
apply. The layout origin is not a proven complete image/load contract, and the
running installed binary remains unqualified.

| Record word | Observed reducer use |
| --- | --- |
| 0 | Aggregate output |
| 1..6 | Six inputs to an unsigned maximum |
| 7 | Optional cap |
| 8 | Untouched by the inspected reducer |

Reducer `0x1e294..0x1e34f` starts the maximum at zero, scans words 1..6, and writes
word 0 if that raw maximum differs from the old output. If global `0x2bba8` is
nonzero and the raw maximum exceeds word 7, it then writes the cap to word 0.
Its return is one for either a raw-maximum difference or a clamp, including when
the final capped output equals the old output. For example, old output 700,
raw maximum 900 and cap 700 produces writes 900 then 700 and returns one.
It is not simply an effective-value-changed flag.

The selected non-AP write fragments place the supplied request value as follows.
They stop before subsequent reduction, policy and hardware calls.

| Mailbox selector bit | Record word written |
| --- | --- |
| 1 | 2 |
| 2 | 3 |
| 3 | 4 |
| 4 | 0, through a separate direct-write path |
| 26 | 6, after remapping the selector to slot 5 |

Channel 5's extra-output tail reads `0x2db94`, which is record 0 word 2. The
reducer does not overwrite that input. Thus it can differ from both the maximum
and capped output. The first channel 5 word combines preserved request high
bits with the handler's selected low bits. Frequency units, peer names, policy
meaning and AP acknowledgement remain unqualified. Related Zuma source names
its first DVFS domain MIF; that is insufficient to declare this saved field a
particular frequency ABI.

## AP source and current DT boundary

Related vendor source is pinned at `057ab18a9cc0e318538b419eafc565a7fbe1d320`.
It is reference source, not a proven match to the installed GrapheneOS driver.

- `cal-if/acpm_dvfs.c` requests its configured channel with a NULL callback.
  Its regular requests are four words: ID, value, operation and a timestamp or
  operation argument. Operations include FREQ_REQ=0, FREQ_GET=1, MARGIN_REQ=2 and
  POLICY_REQ=4. The IPC driver inserts a sequence into word 0 bits 16..21.
- The packaged AP handler also reads four words and dispatches using request
  word 2. Its response-format tail preserves high request bits and writes four
  words. This is a shared FVP handler: the channel 6 model in stage51 instantiates
  that tail with channel 6; it does not prove that only channel 6 uses the format
  or that a real channel 6 request reaches it.
- The reference driver's optional `async_dvfs` client uses buffer-property APIs
  and direct doorbells, but rejects a zero advertised buffer size. No such child
  exists in the current saved DT payloads. It does not establish a channel 5
  receive consumer or a license to override its raw zero length.
- `acpm/acpm_ipc.c` obtains buffer length directly from the descriptor. Its
  TYPE_BUFFER receive branch copies that length and invokes registered callbacks
  with that same length. The earlier pinned-source copy check established that
  zero length copies zero bytes. It would not deliver the extra5 two words.
  Its top IRQ handler clears nonpoll pending bits before threaded dequeue;
  that ordering does not establish our firmware visibility or mask ownership.

The manifest-qualified **2026102101** payloads were examined in full: four base
DTBs and nineteen Android DTBO entries. Each base lists CAL/clock channel 0,
DM/devfreq channel 1, framework 4, SLC 10/11, logging 12, AoC 13 and thermal 9/15;
overlays add PMIC channel 2. None contains an `acpm-ipc-channel` value 3, 5 or 6,
or an `async_dvfs` node. This is absence of literal bindings in saved DT data,
not proof of no dynamic client, other driver, firmware peer or bootloader user.

The related vendor source search found neither DVFS magic literal. A literal
search of the bootloader bundle found the known ACPM sites and unrelated
`ufsfwupdate` entry occurrences. It did not identify a peer handshake. Constants
can be constructed in instructions, and AP addresses can differ; the channel 3
peer remains unresolved.

## Reproduce and next work

```sh
nix develop .#firmware-analysis
python3 -B tools/acpm_fvp_state.py /path/to/qualified/bootloader.img
python3 -B tests/acpm-fvp-state.py /path/to/qualified/bootloader.img
```

Five host tests include 240 reducer cases, ten peer-store cases, edge records,
unsigned values, a signed-branch mutation and a NOP logging-call mutation.
Reducer logging call sites are explicitly skipped after validating the pinned
BLX opcode and target; modeled registers are preserved. State, pointers, cap and
stack are explicit model inputs. No complete initialization, FVP transaction,
logging, hardware control, device access or kernel build occurs. Code/data guards
and instruction/time budgets bound execution. Hook visits include skipped calls.
An independent replay also tests a synthetic AAPCS callback that clobbers caller
saved registers; this is still not execution of real firmware logging.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-ap-contract-52/`,
including the state report, pinned vendor files, current DT extraction and
independent reducer/DT checks. Firmware and extracted vendor sources stay outside
Git. Production kernel pin/config/lock/derivation and phone state are unchanged.

Next, trace actual peer handshake and AP/bootloader uses of these reserved-looking
channels before choosing their receive policy. Keep channels 3/5/6 unresolved,
with no generic zero-length exception. Firmware quiescence, SRAM visibility versus
W1C, IRQ/mask authority, reset fencing and sustained APM holds remain requirements
before PMIC/repeater/PHY/DWC3 activation. Future recovery captures keep the jig attached.

Next: [packaged EL3 handshake and pending-clear ownership](acpm-bootloader-peer.md).
