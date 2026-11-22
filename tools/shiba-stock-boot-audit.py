"""Verify a GrapheneOS Pixel 8 factory image and compare Android v4 boot inputs."""

import argparse
import hashlib
import json
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


# GrapheneOS publishes these two independent public keys in its CLI install guide.
FACTORY_SIGNER = (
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
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("factory", type=Path, help="signed shiba-install-<build>.zip")
    parser.add_argument("--signature", type=Path, help="detached SSH signature (default: <factory>.sig)")
    parser.add_argument("--expected-vbmeta-digest", help="expected SHA-256, e.g. ro.boot.vbmeta.digest")
    parser.add_argument("--candidate-dir", type=Path, help="directory containing the three raw v4 boot images")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="shiba-boot-audit-") as tmp:
            report = audit(args, Path(tmp))
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"shiba-stock-boot-audit: {exc}\n")
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    print()


if __name__ == "__main__":
    main()
