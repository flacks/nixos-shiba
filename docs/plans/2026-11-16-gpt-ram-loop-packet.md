# Read-only GPT RAM-loop phone packet

The parser source check is integrated at `1358ca459fe48e1ed6554b1e4c8270e23abff6e8`
and passes on native ARM. Next prepare one reviewable RAM boot that tests the
running kernel with synthetic loop disks. No physical GPT write, format,
private-original upload, grant or slot change belongs to this packet.

## Userspace implementation

Use the fixed synthetic generator and a separate no-argument C helper. Compile
six 1 MiB images into immutable sparse spans; the helper renders one image at
a time in a dedicated 16 MiB tmpfs. Use only read-only, partition-scanning,
autoclearing loops with a 4096-byte logical block size. Compare every sysfs
partition tuple and total membership, including partition 35, then prove each
loop is unbound before removing its RAM file. Preserve uncertain ownership or
retirement and stop. No arbitrary image/path input, UFS/SG/grant operation or
automatic reset is added.

The source review includes actual-C effect/ownership/cancellation controls,
metadata validation before ordinary device opens, generated-data roundtrips and
explicit kernel loop-API limits. Native qualification executes adapted tests
and the real forbidden-argument entry only. Positive loops are not run on the
shared builder.

Add separate `gpt-parser-loop` and `gpt-parser-debug-utils` packages. Preserve
the 37 original derivations and the newly accepted parser-check derivation.
The compact payload contains the four qualified executables plus this helper;
the six qualified shell scripts remain byte-identical. Inspect real ELF code,
loaders, libraries, relocation and safe entry refusals after native realization.
Integrate exact reviewed source before builds; keep local ARM jobs disabled.

## New image

Reuse the accepted Image and configuration, with kernel SHA256
`884351a6291bc64b5f533927e7338bebd1808d4f6e28be2a902b46cd83f0981a`.
Do not realize a kernel. Keep the established Android v2 addresses, stock DTB
bundle, BusyBox and owner public keys. Append one bare `gpt` token to the
existing command line, retaining its singleton `shiba_trial` token. It enables
the real kernel parser's alternate-GPT fallback; it does not write metadata.

The helper requires `/run` to be tmpfs. The separate image wrapper must mount
a fresh 32 MiB tmpfs at `/run` before invoking the unchanged GPT diagnostic
init. The existing private-original directory preparation accepts this parent
type. Keep all receiver/writer/parser-helper entry manual. PID 1 retains the
unchanged watchdog ownership and 900-second feed window; children close fd 3.

Use new image/controller source identities and fresh output directories.
Never edit or replay the completed November 6 producers. Verify archive,
exact kernel/DTB/script/data/ELF bytes, load windows, header and unpacking.
Independently assess the actual artifact; compilation is not phone acceptance.

## Future phone operation and acceptance

Only after source, native packages, image and bounded controller are concrete,
request fresh artifact-scoped approval. The Pixel was absent during the November
16 read-only inventory. Do not infer current OS/slot/battery from November 6.
Preserve the established exact serial, GrapheneOS B recovery, battery minimum
10%, temperature below 40 C, attached jig and receive-only UART procedure.

The proposed operation is one bootloader entry and one temporary RAM boot,
temporary RNDIS/SSH, one manual helper invocation, then normal SSH reboot and
verified GrapheneOS return, with physical recovery if needed. Collect exact
cohort, command line, helper result and ownership/retirement before concluding
success. Never retry a consumed helper after lost output. Its effects remain
RAM-only, so a whole reset is the fallback for uncertain RAM cleanup.

Runtime acceptance requires all six cases, the expected partition tuples and
verified loop cleanup. Separately prove target hardware reset/bootloader
retention on intact media and surviving-copy repair before any physical GPT
experiment. The 32 GiB Android allocation remains unapplied. Owner restore,
Fi/eUICC continuity and updater ownership remain prerequisites to provisioning.
