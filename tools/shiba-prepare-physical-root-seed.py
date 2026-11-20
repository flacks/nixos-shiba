"""Normalize the reserved resize inode in a sealed legacy Shiba ext4 image."""

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import tempfile


BLOCK = 4096
FANOUT = BLOCK // 4
RESIZE_INODE = 7
# Match ext2fs_create_resize_inode's maximum double-indirect logical size.
RESIZE_INODE_BYTES = (FANOUT**2 + FANOUT + 12) * BLOCK
CHUNK = 1024 * 1024


def invoke(*argv, freeze_write_time=False):
    env = {**os.environ, "LC_ALL": "C"}
    if freeze_write_time:
        # The legacy Mobile image builder records this same reproducible epoch.
        env["E2FSPROGS_FAKE_TIME"] = "1"
    result = subprocess.run(argv, capture_output=True, check=True, text=True, timeout=120, env=env)
    return result.stdout


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check_clean(image):
    output = invoke("e2fsck", "-f", "-n", image)
    if "? no" in output or "still has errors" in output:
        raise ValueError("The legacy ext4 image reports filesystem issues")


def inode_offset(source, size):
    metadata = invoke("dumpe2fs", "-h", source)
    block_size = re.search(r"(?m)^Block size:\s+(\d+)$", metadata)
    features = re.search(r"(?m)^Filesystem features:\s+(.*)$", metadata)
    if not block_size or int(block_size[1]) != BLOCK or not features:
        raise ValueError("Expected a 4 KiB legacy ext4 image")
    options = features[1].split()
    if "resize_inode" not in options or "metadata_csum" in options:
        raise ValueError("Expected the legacy unchecksummed resize inode")
    placement = invoke("debugfs", "-R", f"imap <{RESIZE_INODE}>", source)
    match = re.search(r"located at block (\d+), offset 0x([0-9a-f]+)", placement)
    if not match:
        raise ValueError("Cannot locate the reserved resize inode")
    block, offset = int(match[1]), int(match[2], 16)
    address = block * BLOCK + offset
    if not 0 <= offset <= BLOCK - 128 or address + 128 > size:
        raise ValueError("Resize inode falls outside the legacy image")
    return address


def verify_only_inode_size_changed(original, normalized, address):
    # The lower and upper size words in struct ext2_inode.
    low, high = address + 4, address + 108
    words = ((low, RESIZE_INODE_BYTES & 0xffffffff), (high, RESIZE_INODE_BYTES >> 32))
    changed = 0
    previous = []
    with original.open("rb") as old, normalized.open("rb") as new:
        for offset, value in words:
            old.seek(offset)
            new.seek(offset)
            before, after = old.read(4), new.read(4)
            if after != struct.pack("<I", value):
                raise ValueError("The reserved inode size was not normalized")
            previous.append(struct.unpack("<I", before)[0])
            changed += sum(a != b for a, b in zip(before, after))
        boundaries = ((0, low), (low + 4, high), (high + 4, original.stat().st_size))
        for start, end in boundaries:
            old.seek(start)
            new.seek(start)
            for offset in range(start, end, CHUNK):
                length = min(CHUNK, end - offset)
                if old.read(length) != new.read(length):
                    raise ValueError("Seed normalization changed bytes outside the reserved inode size")
    before = previous[0] | (previous[1] << 32)
    if not 0 < before < RESIZE_INODE_BYTES or not changed:
        raise ValueError("Expected a smaller legacy resize inode")
    return before, changed


def prepare(source, destination, expected_sha256):
    attributes = source.lstat()
    if not stat.S_ISREG(attributes.st_mode) or attributes.st_mode & 0o222:
        raise ValueError("The source seed must be a read-only regular file")
    if attributes.st_size % BLOCK or digest(source) != expected_sha256:
        raise ValueError("The source seed length or SHA256 differs")
    check_clean(source)
    address = inode_offset(source, attributes.st_size)
    with tempfile.TemporaryDirectory(prefix=".shiba-root-seed-", dir=destination.parent) as directory:
        staged = Path(directory) / "root.ext4"
        invoke("cp", "--reflink=auto", "--sparse=always", "--", source, staged)
        if digest(staged) != expected_sha256:
            raise ValueError("Copied seed SHA256 differs from the verified source")
        staged.chmod(0o600)
        invoke("debugfs", "-w", "-R", f"set_inode_field <{RESIZE_INODE}> size {RESIZE_INODE_BYTES}",
               staged, freeze_write_time=True)
        if staged.stat().st_size != attributes.st_size:
            raise ValueError("Seed normalization changed the image length")
        before, changed = verify_only_inode_size_changed(source, staged, address)
        check_clean(staged)
        result = {
            "image": str(destination), "image_bytes": attributes.st_size,
            "image_sha256": digest(staged), "input_sha256": expected_sha256,
            "resize_inode_before": before, "resize_inode_after": RESIZE_INODE_BYTES,
            "changed_bytes": changed,
        }
        staged.chmod(0o400)
        with staged.open("rb") as stream:
            os.fsync(stream.fileno())
        os.link(staged, destination)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source, args.destination.absolute(), args.sha256), sort_keys=True))


if __name__ == "__main__":
    main()
