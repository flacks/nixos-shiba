#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check known Trusty storage labels in a pinned Shiba ZIP against a saved slot capture."""

import argparse
import json
from pathlib import Path
import re
import runpy
import struct
import zipfile

slots = runpy.run_path(str(Path(__file__).with_name("shiba-slot-check.py")))
HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
PROGRAM = struct.Struct("<II6Q")
ELF = b"\x7fELF\x02\x01\x01"
CLIENT = b"com.android.trusty.storage.client."
PORTS = ("tp", "tdp", "td", "tdea", "nsp")
KEYMINT = (b"keymint/secure_deletion_secret_manager.rs", b"keymint/ipc_manager_common.rs")
STORAGE = (b"com.android.trusty.storage.proxy\0", b"fs_init_from_super")


def app_data(image):
    """Accept the read-only PT_LOAD of each separate AArch64 app in these releases."""
    end = 0
    for match in re.finditer(ELF, image):
        start = match.start()
        if start < end or start + HEADER.size > len(image):
            raise ValueError("Overlapping or truncated app header")
        h = HEADER.unpack_from(image, start)
        if (h[1:4] != (3, 183, 1) or h[5] != HEADER.size or h[8] != HEADER.size
                or h[9] != PROGRAM.size or not 1 <= h[10] <= 32):
            raise ValueError("Unexpected app header")
        table = start + h[5]
        limit = table + h[10] * PROGRAM.size
        if limit > len(image):
            raise ValueError("Truncated program headers")
        segments = []
        for offset in range(table, limit, PROGRAM.size):
            kind, flags, pos, _, _, size, mem, _ = PROGRAM.unpack_from(image, offset)
            if kind != 1:
                continue
            if size > mem or start + pos < end or start + pos + size > len(image):
                raise ValueError("Invalid app segment extent")
            end = start + pos + size
            segments.append((flags, start + pos, end))
        if ([segment[0] for segment in segments] != [4, 5, 6]
                or segments[0][1] != start or segments[0][2] < limit):
            raise ValueError("Unexpected app load layout")
        yield image[limit:segments[0][2]]


def inspect_layout(image):
    apps = list(app_data(image))

    def identify(labels):
        hits = [i for i, data in enumerate(apps) if all(label in data for label in labels)]
        if len(hits) != 1:
            raise ValueError("Expected one app with both identifying labels")
        return hits[0]

    km, storage = identify(KEYMINT), identify(STORAGE)
    if km == storage:
        raise ValueError("Conflicting app identities")
    client, server = apps[km], apps[storage]
    counts = {name: client.count(CLIENT + name.encode() + b"\0") for name in PORTS}
    if not sum(counts.values()) or sum(counts.values()) != client.count(CLIENT):
        raise ValueError("Missing or unrecognized KeyMint storage port")
    return {
        "apps": len(apps),
        "keymint_port_literals": counts,
        "storage_init_labels": {
            name: b"init_" + name.encode() + b"_fs\0" in server
            for name in ("rpmb", "ns", "tdp", "nsp")
        },
        "storage_size_diagnostics": {
            "size": b"bad rpmb size" in server,
            "static_size": b"bad static rpmb size" in server,
        },
    }


def inspect_archive(path, capture):
    with path.open("rb") as source:
        digest = slots["digest"](source)
        releases = [*slots["RELEASES"].values(), slots["UPDATE_B"]]
        version = next((v for v, sha in releases if sha == digest), None)
        if not version:
            raise ValueError("Unrecognized factory ZIP")
        source.seek(0)
        with zipfile.ZipFile(source) as archive:
            prefix = f"shiba-install-{version}/bootloader-"
            loader, = [item for item in archive.infolist() if item.filename.startswith(prefix)]
            bundle = archive.read(loader)
    image = bundle[slots["bootloader_ranges"](bundle)["tzsw"]]
    # Only compare tzsw. The full slot checker handles the remaining partitions.
    lines = capture.read_text().splitlines()
    names = set(slots["BOOT"]) | slots["FIRMWARE"] | {"modem"}
    labels = {f"{name}_{suffix}" for name in names for suffix in ("a", "b")}
    if (len(lines) != len(labels) + 2 or lines[0] != slots["IDLE"] or lines[-1] != slots["IDLE"]
            or {line.partition(" ")[0] for line in lines[1:-1]} != labels):
        raise ValueError("Expected a complete idle slot capture")
    length, sha = slots["record"](image)
    rows = [line for line in lines[1:-1] if line.startswith("tzsw_")]
    if sorted(rows) != [f"tzsw_{slot} {length} {sha}" for slot in ("a", "b")]:
        raise ValueError("Expected matching tzsw records on both slots")
    return {"factory": version, "tzsw_matches": ["a", "b"], **inspect_layout(image)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect_archive(args.archive, args.capture), indent=2))
