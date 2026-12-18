"""Verify a GrapheneOS Pixel 8 factory image and compare Android v4 boot inputs."""

import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


# GrapheneOS factory signer list, authenticated by the original Ed25519 key.
# The independent Shiba AVB key is pinned below.
FACTORY_SIGNER = (
    "contact@grapheneos.org ecdsa-sha2-nistp521 "
    "AAAAE2VjZHNhLXNoYTItbmlzdHA1MjEAAAAIbmlzdHA1MjEAAACFBAAFnz739xXfxQWo8zmkThz7ZTDo"
    "Vm+tVR+6CVzeB1Z4WyFNgShqgOyOejb+UqXvfs8XgCteyy3qVKRxeMY4MCMhrgHKm9da+uK5dw6Vvdu8"
    "jgTIObdwYHs2oc1+RWnzIKsg+XlCGdIHwkJ4jIvUWXyFd/oFDtxRbbUSVTCyg1QtcQyhkw==\n"
    "contact@grapheneos.org ssh-ed25519 "
    "AAAAC3NzaC1lZDI1NTE5AAAAIIUg/m5CoP83b0rfSCzYSVA4cw4ir49io5GPoxbgxdJE\n"
)
SHIBA_AVB_KEY_SHA256 = "cd7479653aa88208f9f03034810ef9b7b0af8a9d41e2000e458ac403a2acb233"
BOOT_PARTITIONS = {"boot", "dtbo", "init_boot", "pvmfw", "vendor_boot", "vendor_kernel_boot"}
LOGICAL_PARTITIONS = {"product", "system", "system_dlkm", "system_ext", "vendor", "vendor_dlkm"}
CANDIDATES = ("boot", "init_boot", "vendor_boot")


def run(args, *, stdin=None):
    proc = subprocess.run(args, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode:
        raise ValueError(f"{args[0]} failed: {proc.stdout.decode(errors='replace').strip()}")


def signed_descriptors(avb, blob, release_key):
    header_size = avb["AvbVBMetaHeader"].SIZE
    header = avb["AvbVBMetaHeader"](blob[:header_size])
    aux_start = header_size + header.authentication_data_block_size
    signed_end = aux_start + header.auxiliary_data_block_size
    if signed_end > len(blob):
        raise ValueError("Truncated vbmeta block")
    aux = blob[aux_start:signed_end]
    embedded = aux[header.public_key_offset:header.public_key_offset + header.public_key_size]
    if hashlib.sha256(release_key).hexdigest() != SHIBA_AVB_KEY_SHA256 or embedded != release_key:
        raise ValueError("The embedded key must match the published Pixel 8 verified boot key")
    algorithm, _ = avb["lookup_algorithm_by_type"](header.algorithm_type)
    if algorithm != "SHA256_RSA4096" or header.flags != 0:
        raise ValueError(f"Review the new vbmeta policy: algorithm={algorithm}, flags={header.flags}")
    if not avb["verify_vbmeta_signature"](header, blob[:signed_end]):
        raise ValueError("Invalid vbmeta signature")
    metadata = {
        "algorithm": algorithm,
        "flags": header.flags,
        "key_sha256": SHIBA_AVB_KEY_SHA256,
        "rollback_index": header.rollback_index,
        "rollback_index_location": header.rollback_index_location,
        "signed_bytes": signed_end,
        "sha256": hashlib.sha256(blob[:signed_end]).hexdigest(),
    }

    descriptors = {}
    start = header.descriptors_offset
    for desc in avb["parse_descriptors"](aux[start:start + header.descriptors_size]):
        if isinstance(desc, avb["AvbPropertyDescriptor"]):
            continue
        if isinstance(desc, avb["AvbHashDescriptor"]):
            expected = BOOT_PARTITIONS
        elif isinstance(desc, avb["AvbHashtreeDescriptor"]):
            expected = LOGICAL_PARTITIONS
        else:
            raise ValueError(f"Review the new descriptor type {type(desc).__name__}")
        name = desc.partition_name
        if name not in expected or name in descriptors:
            raise ValueError(f"Unexpected or repeated {type(desc).__name__} for {name!r}")
        digest = desc.digest if name in BOOT_PARTITIONS else desc.root_digest
        if desc.flags != 0 or desc.hash_algorithm != "sha256" or len(digest) != 32:
            raise ValueError(f"Review the new digest policy for {name}")
        descriptors[name] = desc
    missing = (BOOT_PARTITIONS | LOGICAL_PARTITIONS) - descriptors.keys()
    if missing:
        raise ValueError(f"Missing signed descriptors: {', '.join(sorted(missing))}")
    return metadata, descriptors


def super_chunks(names):
    chunks = {}
    for name in names:
        match = re.fullmatch(r"super_([1-9][0-9]*)\.img", name)
        if match:
            chunks[int(match[1])] = name
    if not chunks or sorted(chunks) != list(range(1, len(chunks) + 1)):
        raise ValueError("Expected sequential sparse super chunks starting at 1")
    return [chunks[n] for n in sorted(chunks)]


def extract(archive, name, destination):
    with archive.open(name) as source, destination.open("xb") as out:
        shutil.copyfileobj(source, out, 1024 * 1024)


def verify_partitions(archive, prefix, names, work):
    for name in BOOT_PARTITIONS:
        extract(archive, prefix + name + ".img", work / (name + ".img"))
    chunks = [work / name for name in super_chunks(names)]
    for chunk in chunks:
        extract(archive, prefix + chunk.name, chunk)
    raw = work / "super.raw"
    run(["simg2img", *chunks, raw])
    for chunk in chunks:
        chunk.unlink()
    partitions = []
    for name in sorted(LOGICAL_PARTITIONS):
        partitions.extend(["-p", name + "_a"])
    run(["lpunpack", "--slot=0", *partitions, raw, work])
    raw.unlink()
    for name in LOGICAL_PARTITIONS:
        (work / (name + "_a.img")).rename(work / (name + ".img"))
    # The standard verifier compares both the reconstructed root and the stored tree.
    run(["avbtool", "verify_image", "--image", work / "vbmeta.img"])


def compare_candidate(candidate, stock, desc):
    if not candidate.is_file():
        raise ValueError(f"Missing candidate file: {candidate}")
    with candidate.open("rb") as image, stock.open("rb") as original:
        for stream in (image, original):
            if stream.read(4) == bytes.fromhex("3aff26ed"):
                raise ValueError(f"Raw image required for byte comparison: {stream.name}")
            stream.seek(0)
        digest = hashlib.new(desc.hash_algorithm, desc.salt)
        whole = hashlib.sha256()
        covered = size = 0
        same_prefix = True
        while block := image.read(1024 * 1024):
            whole.update(block)
            size += len(block)
            signed = block[:desc.image_size - covered]
            if signed:
                if original.read(len(signed)) != signed:
                    same_prefix = False
                digest.update(signed)
                covered += len(signed)
    if covered < desc.image_size:
        status = "incomplete"
    elif digest.digest() == desc.digest:
        status = "matches"
    else:
        status = "differs"
    return {
        "image_bytes": size, "sha256": whole.hexdigest(), "signed_range_bytes": desc.image_size,
        "compared_bytes": covered, "prefix_matches_stock": same_prefix, "signed_range": status,
    }


def base_trees(bundle):
    trees = []
    offset = 0
    while offset < len(bundle):
        if len(bundle) - offset < 40:
            raise ValueError("Truncated FDT header in vendor_kernel_boot")
        magic, size = struct.unpack_from(">II", bundle, offset)
        if magic != 0xd00dfeed or not 40 <= size <= len(bundle) - offset:
            raise ValueError("Invalid FDT extent in vendor_kernel_boot")
        trees.append(bundle[offset:offset + size])
        offset += size
    return trees


def overlay_entries(table):
    # Version 0 of Android's dt_table_header and dt_table_entry.
    if len(table) < 32:
        raise ValueError("Truncated Android DT table header")
    magic, total, header, stride, count, start, _, version = struct.unpack_from(">8I", table)
    if (magic, version, header, stride) != (0xd7b7ab1e, 0, 32, 32):
        raise ValueError("Unsupported Android DT table layout")
    end = start + count * stride
    if not count or not header <= start < end <= total <= len(table):
        raise ValueError("Invalid DT entry table extent")
    entries = []
    for pos in range(start, end, stride):
        size, offset, board_id, rev, *custom = struct.unpack_from(">8I", table, pos)
        if size < 40 or offset < end or offset + size > total:
            raise ValueError("Overlay extends outside the signed DT table")
        entries.append((offset, size, board_id, rev, custom))
    return entries


def device_tree_report(work, descriptors, base_index, overlay_index):
    def signed_bytes(name):
        with (work / (name + ".img")).open("rb") as image:
            size = descriptors[name].image_size
            data = image.read(size)
        if len(data) != size:
            raise ValueError(f"Truncated signed range in {name}")
        return data

    vendor = work / "vendor-kernel-signed.img"
    vendor.write_bytes(signed_bytes("vendor_kernel_boot"))
    unpacked = work / "vendor-kernel"
    run(["unpack_bootimg", "--boot_img", vendor, "--out", unpacked])
    bundle = (unpacked / "dtb").read_bytes()
    trees = base_trees(bundle)
    table = signed_bytes("dtbo")
    entries = overlay_entries(table)
    if not (0 <= base_index < len(trees) and 0 <= overlay_index < len(entries)):
        raise ValueError("Selected DTB or DTBO index outside this release")

    def query(*args):
        return subprocess.check_output(["fdtget", *args], text=True).splitlines()

    def root_property(path, name, fmt):
        lines = query("-t", fmt, path, "/", name)
        if len(lines) != 1 or not lines[0]:
            raise ValueError(f"Expected one nonempty {name} at the device tree root")
        return lines[0]

    base_layouts = []
    for i, tree in enumerate(trees):
        base_file = work / f"base-{i}.dtb"
        base_file.write_bytes(tree)
        base_layouts.append({"sha256": hashlib.sha256(tree).hexdigest(),
                             "soc_children": sorted(query("-l", base_file, "/soc_compatible"))})
    offset, size, board_id, revision, custom = entries[overlay_index]
    overlay = work / "board.dtbo"
    payload = table[offset:offset + size]
    overlay.write_bytes(payload)
    payload_id = int(root_property(overlay, "board_id", "x"), 16)
    payload_rev = int(root_property(overlay, "board_rev", "x"), 16)
    if (board_id, revision) != (payload_id, payload_rev):
        raise ValueError("DT table identity differs from the board overlay")
    merged = work / "board.dtb"
    run(["fdtoverlay", "-i", work / f"base-{base_index}.dtb", "-o", merged, overlay])
    return {
        "base_index": base_index, "base_count": len(trees), "bases": base_layouts,
        "bundle_sha256": hashlib.sha256(bundle).hexdigest(),
        "overlay_index": overlay_index, "overlay_count": len(entries), "board_id": board_id,
        "board_rev": revision, "custom": custom, "overlay_sha256": hashlib.sha256(payload).hexdigest(),
        "matching_id_rev_indices": [i for i, entry in enumerate(entries) if entry[2:4] == (board_id, revision)],
        "model": root_property(merged, "model", "s"),
        "merged_bytes": merged.stat().st_size, "merged_sha256": hashlib.sha256(merged.read_bytes()).hexdigest(),
        "reserved_memory_children": sorted(query("-l", merged, "/reserved-memory")),
    }


def audit(args, work):
    avbtool = shutil.which("avbtool")
    if not avbtool:
        raise ValueError("avbtool is required")
    avb = runpy.run_path(avbtool)
    allowed = work / "allowed_signers"
    allowed.write_text(FACTORY_SIGNER, encoding="ascii")
    with args.factory.open("rb") as factory:
        signature = args.signature or Path(str(args.factory) + ".sig")
        run(["ssh-keygen", "-Y", "verify", "-f", allowed, "-I", "contact@grapheneos.org",
             "-n", "factory images", "-s", signature], stdin=factory)
        factory.seek(0)
        factory_sha256 = hashlib.file_digest(factory, "sha256").hexdigest()
        with zipfile.ZipFile(factory) as archive:
            members = archive.namelist()
            roots = [n for n in members if re.fullmatch(r"shiba-install-[0-9]{10}/vbmeta\.img", n)]
            if len(roots) != 1 or len(set(members)) != len(members):
                raise ValueError("Expected one Shiba release with unique ZIP members")
            prefix = roots[0].split("/")[0] + "/"
            names = [n[len(prefix):] for n in members if n.startswith(prefix)]
            vbmeta = archive.read(prefix + "vbmeta.img")
            metadata, descriptors = signed_descriptors(avb, vbmeta, archive.read(prefix + "avb_pkmd.bin"))
            if args.expected_vbmeta_digest and metadata["sha256"] != args.expected_vbmeta_digest:
                raise ValueError("Signed vbmeta digest differs from the expected digest")
            (work / "vbmeta.img").write_bytes(vbmeta)
            verify_partitions(archive, prefix, names, work)
    report = {
        "release": prefix.removeprefix("shiba-install-").rstrip("/"),
        "factory_sha256": factory_sha256, "vbmeta": metadata, "verified_partitions": {},
    }
    for name, desc in sorted(descriptors.items()):
        direct = name in BOOT_PARTITIONS
        report["verified_partitions"][name] = {
            "type": "hash" if direct else "hashtree", "image_bytes": desc.image_size,
            "algorithm": desc.hash_algorithm, "flags": desc.flags, "salt": desc.salt.hex(),
            "digest": (desc.digest if direct else desc.root_digest).hex(),
        }
    if args.candidate_dir:
        report["candidates"] = {
            name: compare_candidate(args.candidate_dir / (name + ".img"), work / (name + ".img"), descriptors[name])
            for name in CANDIDATES
        }
    if args.device_tree is not None:
        report["device_tree"] = device_tree_report(work, descriptors, *args.device_tree)
    return report


def export_matching_boot(boot, output, expected):
    """Keep a full factory boot image only if it matches the measured partition."""
    if boot.stat().st_size != 64 * 1024 * 1024:
        raise ValueError("Expected a complete 64 MiB Shiba boot partition")
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        candidate = Path(directory) / "boot.img"
        with boot.open("rb") as source, candidate.open("xb") as dest:
            shutil.copyfileobj(source, dest, 1024 * 1024)
            dest.flush()
            os.fchmod(dest.fileno(), 0o400)
            os.fsync(dest.fileno())
        with candidate.open("rb") as check:
            if hashlib.file_digest(check, "sha256").hexdigest() != expected:
                raise ValueError("Factory boot image differs from the full measured partition")
        os.link(candidate, output)
        parent = os.open(output.parent, os.O_DIRECTORY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    return {"sha256": expected, "bytes": boot.stat().st_size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("factory", type=Path, help="signed shiba-install-<build>.zip")
    parser.add_argument("--signature", type=Path, help="detached SSH signature (default: <factory>.sig)")
    parser.add_argument("--expected-vbmeta-digest", help="expected SHA-256, e.g. ro.boot.vbmeta.digest")
    parser.add_argument("--candidate-dir", type=Path, help="directory containing the three raw v4 boot images")
    parser.add_argument("--export-matching-boot", type=Path, help="new private file for a verified full boot image")
    parser.add_argument("--expected-boot-sha256", help="full SHA-256 of the corresponding device boot partition")
    parser.add_argument("--device-tree", type=int, nargs=2, metavar=("DTB_INDEX", "DTBO_INDEX"),
                        help="apply an explicitly selected stock board overlay to a stock SoC tree")
    args = parser.parse_args()
    if (args.export_matching_boot is None) != (args.expected_boot_sha256 is None):
        parser.error("--export-matching-boot and --expected-boot-sha256 must be used together")
    if args.expected_boot_sha256 is not None and not re.fullmatch("[a-f0-9]{64}", args.expected_boot_sha256):
        parser.error("expected a lowercase SHA-256 of the full boot partition")
    try:
        with tempfile.TemporaryDirectory(prefix="shiba-boot-audit-") as tmp:
            report = audit(args, Path(tmp))
            if args.export_matching_boot is not None:
                report["exported_boot"] = export_matching_boot(
                    Path(tmp) / "boot.img", args.export_matching_boot, args.expected_boot_sha256)
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"shiba-stock-boot-audit: {exc}\n")
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    print()


if __name__ == "__main__":
    main()
