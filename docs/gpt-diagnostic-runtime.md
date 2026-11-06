# Original GPT diagnostic runtime

The separate `gpt-original-receiver` and `gpt-debug-utils` packages prepare the
accepted GPT kernel/worker for a later RAM diagnostic. They preserve the existing
qualified package outputs. No private GPT bytes are package or image inputs.

The image entry exports `mainline-gpt-original-v1` and `core_gpt1`, then runs
`/libexec/gpt-debug-init.sh`. Startup checks root, PID 1 and exact release
`7.3.0-rc7-shiba-gpt-original1`. It creates a fresh 2 MiB tmpfs at
`/run/shiba-gpt-original`, mode 0700 with nodev/nosuid/noexec, then exposes the
established RNDIS address and authenticated RAM-only SSH identity. PID 1 owns
watchdog fd 3 and the unchanged 900-second feed window. External BusyBox helpers,
HTTP, SSH and the host probe close that descriptor.
Identity and metadata commands must succeed as well as return the expected
content; startup caches the checked release and telemetry errors stop the loop.

Neither helper starts automatically. Publishing an asset does not request a
grant or start the writer. The payload contains four relocated binaries:
Dropbear, Dropbearkey, `shiba-gpt-receive` and the accepted `shiba-ufs-gpt` worker.
Shell modules are installed after the upstream extra-utils ELF relocation pass.

## Private stdin delivery

`/bin/shiba-gpt-receive` accepts no arguments. It requires the fixed trial and
release, root and the held private RAM directory. A one-use `receive-once`
marker consumes the attempt, including a failed upload. Existing originals,
staging files, worker markers and symlinks refuse admission.

The stream is exactly 45,056 bytes: the original 24 KiB primary snapshot followed
by the original 20 KiB backup snapshot. EOF is required. Both hashes match the
accepted worker's source bindings. A 30-second monotonic input budget uses
nonblocking input and fresh clock checks after readiness and read/EOF. Scheduler
or kernel delays cannot be preempted by this userspace check.

Only after authentication does the receiver revalidate the directory, write a
private staging file, change it to 0400, sync and close it, then publish
`originals.bin` with atomic no-replace rename and directory sync. It never opens
a device, writes a grant or invokes the worker. The worker independently
revalidates the file and full on-device originals before its own admission.

Diagnostics contain only fixed gate names and counts after owned descriptors
retire. Lost output is not permission to upload again. A failed publication may
have created the target; `publication_attempted` records that uncertainty and
the once marker remains. Inspect the private state rather than retrying or
automatically starting the writer. Other privileged processes must be excluded
operationally; these checks do not constrain arbitrary root activity.

## Verification boundaries

The receiver tests execute the actual C against synthetic RAM files, pipes and
sockets. They cover 20 input, permissions, ownership, cancellation and
publication cases plus four explicit readiness/read/EOF clock controls.
Publication faults and deadline scheduling are adapted; source pins are compared
with the unchanged worker. A real concurrent directory-permissions change and
late EOF were reproduced before correction.

Runtime tests execute the actual shell and child descriptor behavior, with
adapted mount, UID/PID, configfs, network and watchdog state. Controls inject
automatic helper launches after asset publication and require refusal. Native
package qualification checks actual ELF relocation and safe argument refusal;
packed archive, authentication and image/load-window checks are separate.

The Image/worker already have native artifact acceptance. This source does not
grant a phone boot or write. Read-only recovery/parser controls, surviving-copy
repair and safe bootloader retention remain required before a metadata-write
experiment. The proposed 32 GiB Android allocation remains unapplied.
