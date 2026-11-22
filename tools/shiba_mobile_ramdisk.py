"""Split a Mobile NixOS newc archive while retaining its encoded records."""

import hashlib
from pathlib import PurePosixPath
import re
import shlex
import stat
from typing import NamedTuple


class Entry(NamedTuple):
    encoded: bytes
    data_at: int
    size: int
    mode: int
    links: int
    identity: tuple

    def content(self):
        return self.encoded[self.data_at:self.data_at + self.size]


def align(n, multiple):
    return n + (-n % multiple)


def read_archive(data):
    records = {}
    pos = 0
    while pos + 110 <= len(data) and data[pos:pos + 6] in (b"070701", b"070702"):
        if not re.fullmatch(rb"[0-9a-fA-F]{104}", data[pos + 6:pos + 110]):
            raise ValueError("Invalid hexadecimal newc header")
        fields = [int(data[i:i + 8], 16) for i in range(pos + 6, pos + 110, 8)]
        size, namesize = fields[6], fields[11]
        name_end = pos + 110 + namesize
        start = align(name_end, 4)
        end = align(start + size, 4)
        if namesize < 2 or end > len(data) or data[name_end - 1] != 0:
            raise ValueError("Truncated newc record")
        name = data[pos + 110:name_end - 1].decode()
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\0" in name or str(path) in records:
            raise ValueError(f"Invalid or duplicate newc path {name!r}")
        entry = Entry(data[pos:end], start - pos, size, fields[1], fields[4],
                      (fields[7], fields[8], fields[0]))
        if entry.encoded[:6] == b"070702" and (sum(entry.content()) & 0xffffffff) != fields[12]:
            raise ValueError(f"Wrong newc checksum for {name}")
        if name == "TRAILER!!!":
            if size or any(data[end:]):
                raise ValueError("Extra content following the newc trailer")
            return records, entry
        records[str(path)] = entry
        pos = end
    raise ValueError("Incomplete newc archive")


def check_backup_path(records):
    if any(name == "lib/modules.android" or name.startswith("lib/modules.android/") for name in records):
        raise ValueError("The path reserved for the stock module directory is occupied")


def handoff(records):
    def store_link(name):
        entry = records[name]
        target = entry.content().decode()
        if (not stat.S_ISLNK(entry.mode) or not target.startswith("/nix/store/")
                or str(PurePosixPath(target)) != target or ".." in PurePosixPath(target).parts
                or target[1:] not in records):
            raise ValueError(f"Expected {name} to link into the included Nix store")
        return target

    original = store_link("init")
    modules = store_link("lib/modules")
    utilities = str(PurePosixPath(store_link("bin/sh")).parent)
    if not stat.S_ISDIR(records[modules[1:]].mode) or records["init"].links != 1:
        raise ValueError("Unexpected Mobile module directory or init link")
    for app in ("mv", "ln", "readlink", "sh", "busybox"):
        if f"{utilities[1:]}/{app}" not in records:
            raise ValueError(f"Missing early userspace utility {app}")
    return f'''#!/bin/sh
set -eu
set -f
utilities={shlex.quote(utilities)}
expected={shlex.quote(modules)}
modules=/lib/modules
stock=/lib/modules.android
if [ -L "$modules" ]; then
    [ "$("$utilities/readlink" "$modules")" = "$expected" ] || exit 1
else
    [ -d "$expected" ] && [ -d "$modules" ] && [ ! -e "$stock" ] && [ ! -L "$stock" ] || exit 1
    "$utilities/mv" "$modules" "$stock"
    "$utilities/ln" -s "$expected" "$modules"
fi
exec {shlex.quote(original)} "$@"
'''.encode()


def regular_init(entry, script):
    header = bytearray(entry.encoded[:entry.data_at])
    header[14:22] = b"000081ed"  # S_IFREG | 0755.
    header[54:62] = f"{len(script):08x}".encode()
    if header[:6] == b"070702":
        header[102:110] = f"{sum(script) & 0xffffffff:08x}".encode()
    record = bytes(header) + script
    return record.ljust(align(len(record), 4), b"\0")


def split_mobile(data):
    records, trailer = read_archive(data)
    check_backup_path(records)
    script = handoff(records)
    generic, store = [], []
    link_groups = {}
    for name, entry in records.items():
        in_store = name == "nix" or name.startswith("nix/")
        if entry.links > 1 and not stat.S_ISDIR(entry.mode):
            if link_groups.setdefault(entry.identity, in_store) != in_store:
                raise ValueError("A hard link crosses the ramdisk split")
        group = store if in_store else generic
        group.append(regular_init(entry, script) if name == "init" else entry.encoded)

    def finish(group):
        raw = b"".join(group) + trailer.encoded
        return raw.ljust(align(len(raw), 512), b"\0")

    return finish(generic), finish(store), {
        "generic_entries": len(generic), "store_entries": len(store),
        "handoff_sha256": hashlib.sha256(script).hexdigest(),
    }
