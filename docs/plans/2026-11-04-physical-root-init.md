# Physical encrypted-root initialization

Continue task 6 with the reviewed 32 GiB userdata / 196.83 GiB Linux proposal
and root kernel. The original UFS/RNDIS/SSH milestone is complete. Installation
and driver parity continue through the Shiba board; no goal needs recreating.
This source work grants no phone boot, partition write or Android reset.

The persistent profile must verify the reviewed GPT before requesting the
kernel's root write grant, then retain authenticated LUKS unlock, the actual
mounted generation and watchdog handoff. Keep the working RAM profile intact.

Bind a SHA256 digest to a fixed-domain encoding of the PMBR's first 512 bytes,
both declared 92-byte GPT headers and both complete 16 KiB entry arrays. These
are taken from the separately validated and reviewed proposed copies, including
their CRC fields and all partition attributes. Ignore unspecified header and
PMBR padding. Initial policy binds boot attributes strictly; a changed layout or
attribute set requires a fresh reviewed binding, never automatic adoption.

Implement the canonical encoding in the host tool and the actual Ruby task,
then compare their bytes using synthetic metadata. A matching digest binds both
GPT structures to the known valid proposal; the task does not independently
recalculate CRCs. The producer must verify the actual proposed pair against
originals and the independent review before supplying a digest to Nix.

The task owns bounded BusyBox children while PID 1 feeds the watchdog. Read the
two native regions through a held read-only, direct-I/O block descriptor into
private /run files. Hash the canonical data through an owned helper. Only after
the digest matches may an owned child write the fixed request to the held sysfs
grant descriptor. Check the returned status, grant state and disk/root RO flags.
No passphrase, key or raw GUID enters argv, Git, Nix configuration or logs.

Add only the conditional physical-root dependencies in Mobile's LUKS and
switch-root code. Supply the task/module from this repo and a separate patched
Mobile source output. The physical profile disables RAM delivery, selects
/dev/disk/by-partlabel/nixos-root and uses kernel-root-mobile. Validate the real
mapper, its sda35 slave, mounted ext4 filesystem and immutable generation files
before switching root. Keep key-only SSH, USB/networkd and watchdog ownership.

Use focused Python/Ruby controls first, actual Nix module/task-graph evaluation
next, then the actual native MRuby/BusyBox payload. Source and generated data
receive separate review. A real physical-root boot and cold persistence remain
hardware requirements after a reviewed install/rollback procedure and fresh
artifact-scoped approval. Android's existing encrypted F2FS cannot be shrunk by
changing the partition table; backup and deliberate recreation remain required.
