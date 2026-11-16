# GPT recovery parser controls

Continue task 6 from the accepted November 6 diagnostic runtime. The next
observable result is a set of synthetic GPT cases checked by the exact pinned
Linux EFI parser, with enough provenance to distinguish parser behavior from
our recovery policy. This slice does not boot or write the phone.

## Source and approach

Base Nix source is `40b5c187604c8642dc72bafee4ed61dd51d690bf`; Linux is
`2f4e509e7de57bdc30f55d68fb8fd2c6267e1cd0`. Keep existing products and both
kernel pins unchanged. Use whole `block/partitions/efi.c` and `efi.h`, adapting
their includes and kernel environment without changing parser statements.
RAM sector reads, allocation, logging and partition publication are adapters.
The `gpt` command-line effect is selected in the harness; boot-option delivery
and real block/loop/kernel behavior remain later target acceptance.

A Python-only CRC model cannot establish Linux parser selection. A target
loop-disk experiment would test the running kernel but needs a separately
reviewed image, phone approval and recovery route. Compile and exercise the
actual parser now; retain the same synthetic cases for that later experiment.
This is the implementation choice for the already requested recovery work.

## Parser fixture lane

New files:

- `tools/shiba_gpt_fixtures.py`: deterministic synthetic GPT bytes with fixed
  public GUIDs; no private snapshot input, block operations or apply command.
- `tests/gpt-parser-fixtures.py`: generator checks and actual C parser runner.
- `tests/gpt-linux-parser.c`: bounded stdin/RAM adapter and observed result.
- `tests/gpt-parser-kernel-shim.h`: explicit kernel-ABI substitutions.

Use native 4 KiB logical blocks, 34- and 128-entry tables and entry 35, with a
512-byte geometry control. Record 512-byte sector reads separately from logical
LBAs. Cover healthy copies, bad primary header/table, bad backup, both copies
bad, invalid protective MBR and valid but different primary/backup tables.

Required distinctions:

- Without `force_gpt`, an invalid primary does not discover the last-LBA backup.
- With `force_gpt`, a valid backup can supply partitions after primary failure.
- A valid primary remains preferred when the backup is bad or disagrees.
- Parser acceptance of one valid copy is not authorization to repair or resize.
- No callback writes media; malformed geometry and truncated input refuse
  within bounded memory and read ranges.

Start each new behavior with a meaningful failing control and preserve the
failing command/results. Exercise the actual source bodies; tests must not
replace the parser with a second algorithm. Pin and check the C/header hashes.

## Native qualification

Add one separate `gpt-parser-check` derivation in `pkgs/gpt-parser-check` and
register it in `packages.nix`. It receives `inputs.linux-shiba-gpt` as source,
not a kernel derivation. Reuse the project's native ARM assertions and fileset
packaging. Keep all existing derivation identities exact.

Run host checks first, obtain independent source review, then integrate the
exact source into the canonical checkout before native realization. Build only
this test package on Pyrocene with an explicit builder and local jobs disabled.
Keep compiler commands, actual ARM binary/results and source identities in the
result. No kernel realization, new Image, QEMU, root namespace or loop device
is part of this check. Inspect the realized output separately from source review.

## Reboot-retention lane

Read the saved stock Shiba DTBs, current PMU/reboot drivers and matching Google
Shusky source. Record the reboot-mode setter and its consumer separately.
Distinguish controlled warm reboot, cold PSCI reset, panic and spontaneous
watchdog expiry. A normal return to GrapheneOS B does not keep Android off.
Publish a source-grounded next experiment, not an inferred register write.
Only this lane's evidence memo is written outside the repo; no reset behavior
changes are authorized by a source finding alone.

## Review and closeout

Review implementation and fixture/native evidence independently. Record source
and hardware limits in a short contract document. Update task 6, XWiki and the
chronological Obsidian notebook, then the continuation checkpoint and memory.
Keep task 6 open: surviving-copy repair, bootloader retention, private RAM
delivery on the phone, owner restore and provisioning still precede installed
encrypted UFS-root acceptance. The 32 GiB Android allocation remains unapplied.
