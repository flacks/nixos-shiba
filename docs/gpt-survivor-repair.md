# Original-layout surviving-copy GPT repair

`tools/shiba-ufs-gpt-repair-core.h` is a separate synchronous C core for restoring
one damaged GPT copy to its authenticated original. The `gpt-repair-check`
package runs it against public synthetic RAM media and installs test reports.
There is no device adapter, executable writer, boot-image integration or kernel
permission in this package. The original `gpt_transaction` remains unchanged.

The supported profile is deliberately narrow: 62,436,352 native 4096-byte blocks,
34 declared 128-byte entries, four reserved table blocks per copy, primary
snapshot of 24,576 bytes and backup snapshot of 20,480 bytes. The protective MBR
uses the captured saturated size convention. Fixtures emulate the two edge
spans with public identities; they do not allocate a full disk or consume a
phone backup.

Entry 34 must be `userdata` at native LBAs 2,449,894 through 62,436,346;
this entrypoint does not accept the proposed resized or 35-entry layout.

## Admission and completion

The caller supplies explicit snapshot lengths, both archive SHA256 values and
the requested victim role. The core authenticates both archives and validates
their actual header/table CRCs, reciprocal geometry, mirrored table bytes,
partition bounds and identities. It reads both live spans twice and requires
stability. Exactly one complete live copy must match its authenticated archive.

The other copy must have supported CRC damage within the archived format and
geometry. Header and table divergence are checked independently: a CRC-valid
different component refuses even if the other component has a bad CRC. Unknown
geometry, changed reserved bytes, ambiguous PMBR, two damaged copies, two intact
copies and a mismatched requested role all refuse before admission. The whole
primary PMBR block must match; this core never writes LBA 0.

Admission uses a new role-aware callback, with no fallback to the original
undirected grant. The only write sequence is the victim's four complete table
blocks followed by its header. Each write requires a checked whole-LUN flush,
exact block readback and complete survivor comparison. Final acceptance requires
both full snapshots to equal the archives. Any attempted arm is followed by a
close attempt, including failed or uncertain arms. Failed/cancelled operations
stop without retry or switching roles and retain recovery/quarantine requirements.

Callbacks must return only after their commands retire. `can_begin` is a
preflight check, not a lock: exclusive producer ownership must hold across every
read, grant, write and close. Current-cohort archive provenance is also a caller
precondition; matching bytes cannot establish freshness. A successful repair
does not independently authorize firmware release or bootloader selection.

## Focused checks

Run the actual C RAM model with explicit OpenSSL development/library paths:

```sh
python3 tests/ufs-gpt-repair.py --openssl-dev "$OPENSSL_DEV" \
  --openssl-lib "$OPENSSL_LIB" --evidence "$TMPDIR/gpt-repair-check.json"
```

The wrapper uses the native compiler and UBSan. The Nix package requires native
`aarch64-linux` build and host platforms; development realizations use Pyrocene
with local jobs disabled. It does not realize a kernel. Existing package source
file sets remain unchanged.

## Remaining storage work

This RAM model does not qualify physical GPT repair. The existing kernel grant
admits a different four-block sequence and cannot express primary-only repair
without touching the survivor. A separate role-bounded kernel policy and an
independently qualified bootloader quarantine/reset-retention path are required
before a physical repair experiment. Fresh private backups, a recovery route
and a concrete approved write plan remain prerequisites.

The proposed 32 GiB GrapheneOS / approximately 196.83 GiB encrypted Linux split
is still unapplied. Current GrapheneOS A, modem/eUICC state and all phone storage
remain outside this offline slice.
