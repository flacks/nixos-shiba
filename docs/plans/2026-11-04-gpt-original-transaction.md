# Qualify original GPT writes before changing the layout

The 32 GiB Android proposal is generated and reviewed, but remains unapplied.
Stage 92 proved that the physical-root init refuses the original layout before
granting root writes. The next storage qualification should rewrite the original
bytes at the four native blocks that the proposal would eventually change.

Changing the backup copy first can expose a valid smaller userdata partition
before the primary copy is committed. The existing full-size F2FS filesystem
cannot safely run with that geometry. Watchdog recovery into Android therefore
does not provide a sufficient recovery procedure for the changed-layout test.

## This implementation

Add `tools/shiba_storage_transaction.py` and
`tests/storage-transaction.py`. Reuse the reviewed original-layout validation and
proposal generator without modifying them. Accept private regular-file snapshots,
the inventory, assessment and proposal manifest. Regenerate the exact proposal
and require both proposed copies and every manifest field to agree. Read the root
identity from the private manifest, never from a command-line argument.

Prepare only the existing original blocks, ordered as backup table, backup
header, primary table, primary header. Each payload is exactly 4096 bytes. Bind
the original and proposed snapshots, proposal manifest, offsets, payload hashes
and required checks in a manifest. Create a new private directory with read-only
artifacts. There is no device writer, Fastboot command or apply option.
The library writer validates the four fixed payload names, immutable block sizes,
operation order, geometry, hashes and fixed transaction contract before creating
the output directory. Require final direct equality of both complete original
snapshots after the per-write checks, before returning to Android.

Use behavioral tests for exact block extraction, source/proposal refusal, private
file handling and the CLI. Independently decode CRCs in a synthetic transaction
model: every completed original rewrite preserves both original copies, and a
single corrupted in-flight block leaves the other original copy valid. This
model does not prove controller ordering, real power-loss behavior or firmware
selection. Run the existing GPT and expansion tests as regressions.

Review the exact candidate before integrating it, then generate and independently
check a private packet from the saved stage 91 originals and reviewed proposal.
Record the evidence in XWiki, the notebook and task 6.

## Subsequent work

Before a hardware test, implement and review a separate opt-in kernel metadata
profile and worker: initially read-only, exact original-layout admission, only
these four native block writes, bounded redispatch and whole-LUN flushes, direct
readback and copy-validity checks, and explicit handling of uncertain completion.
This host manifest supplies no device authorization.

Before applying the proposed layout, finish affected-data backup and owner
restore coverage, Android boot quarantine through partial commit and rollback,
deliberate userdata recreation, and the controlled OTA ownership procedure.
Existing boot_a backups do not cover Android userdata, metadata or modem state.
Qualify a full encrypted-root RAM boot against the new layout before installing
the Linux boot slot. Keep GrapheneOS B and the current Fi/eUICC continuity plan.
