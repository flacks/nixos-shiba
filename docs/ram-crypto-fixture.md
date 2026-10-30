# Disposable LUKS2/ext4 RAM fixture

The next Shiba boot fixture uses the qualified `-shiba-crypto-ram1` kernel and
compact crypto-debug-utils. `crypto-ram-init.sh` selects trial80 and the existing
900-second PID1 watchdog policy. PID1 launches the worker only after owning the
watchdog; the worker closes inherited FD3 and waits for each bounded foreground
command while PID1 keeps feeding independently. No timer/reset control changes
are involved. The stage79 reset timing discrepancy remains unresolved.

The worker accepts no arguments. It requires a fresh RAM scratch directory,
unused loop0, no existing named mapping, the expected kernel/watchdog context,
and all66 physical UFS nodes read-only. Preflight refusals report the failed
gate. It mounts a private128MiB tmpfs, creates one64MiB backing file and binds
only loop0. The public disposable password/KDF parameters are fixture values;
they are not installed-root credentials or policy.

The transaction formats LUKS2/AES-XTS-512/Argon2id, opens its mapping, builds
ext4, writes a known143360-byte payload, flushes that filesystem and compares
the bytes. It unmounts/closes, requires a wrong-password authentication error
with no mapping left behind, then reopens/fscks/mounts and compares the data
again. Loop identity, private file properties, mapper graph/crypt target and
actual mount identity are checked before data operations. All writes stay in
the verified RAM chain; the separate read-only probe captures the four-LUN/
partition inventory and two direct64KiB boot_b reads.

Cleanup only unmounts, closes or detaches resources whose identities still
match. A changed/foreign dependency or a failed inverse operation produces
cleanup failure and an unaccepted terminal record; it does not force removal.
The worker publishes `/run/shiba-crypto-ram/result.json` only after foreground
commands and cleanup return. SSH timeout alone is not retirement evidence.

The source/native checks distinguish their boundaries: real tmpfs file guards;
modeled loop/mapper/mount metadata; command-failure and corruption tests; actual
packed ARM ash in isolated chroots with explicit device-command adapters; and
real compact crypto/ext4 tools on separate private regular RAM files. The native
worker tests caught a mapper symlink identity bug, fixed with `stat -L`; cleanup
assertions use concrete fixture paths to avoid following absolute sysfs aliases
outside the test chroot. Builder loop/DM devices are never opened by these tests.
The parent gate also runs against real procfs in a PID namespace: a direct
PID1 child passes and a nested child fails. Its builtin shell reader opens
`/proc/self/status` in the worker itself; an external reader would see its own
process and incorrectly reject the real worker.

The host observer binds trial80's USB identity, kernel/variant and SSH host key
to the receive-only UART capture. It requires an accepted terminal JSON record,
agreement with the UART completion, the worker PID gone, and independent
readback showing no loop binding, named mapper or scratch mount. Its read-only
SSH query also verifies PID1's mount namespace and all66 physical UFS nodes
read-only. Two direct boot_b read hashes and62 Android label/node associations
must match; Android partition geometry is not compared. PID1's feed count must
advance during observation. Failed SSH or an elapsed deadline never establishes
worker retirement. Shared host-network cleanup preserves the prior interface
state and follows identity through a rename.

Focused tests cover the real host entry point and collector through explicit
USB/SSH/clock adapters, strict UART/JSON parsing, resource cleanup readbacks,
and the actual POSIX SSH query against fixture paths. Image/native evidence is
separate from phone mapped-I/O acceptance. The next hardware trial still needs
fresh artifact-scoped owner approval. Real UFS filesystem persistence, allocation
and headless Mobile NixOS unlock/recovery/stage2 watchdog handoff remain later
requirements. Evidence stays outside Git under
~/Sources/linux/pixel8-shiba/artifacts/ram-crypto-fixture-source/ and
~/Sources/linux/pixel8-shiba/artifacts/mainline-ram-crypto-80/.
