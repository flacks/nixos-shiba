"""Pack an audited Mobile NixOS v4 rehearsal into Shiba's stock platform ramdisk slot."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zipfile


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unpack(image, directory):
    raw = subprocess.check_output(["unpack_bootimg", "--boot_img", image, "--out", directory,
                                   "--format=mkbootimg", "-0"])
    if not raw.endswith(b"\0"):
        raise ValueError("Incomplete unpack_bootimg arguments")
    return raw[:-1].decode().split("\0")


def values(args, flag):
    return [args[i + 1] for i, arg in enumerate(args) if arg == flag]


def platform_table(args, names):
    if (values(args, "--header_version") != ["4"] or values(args, "--ramdisk_name") != names
            or values(args, "--ramdisk_type") != ["1"] * len(names)):
        raise ValueError("The vendor ramdisk table has changed")


def platform_metadata(path):
    # Android vendor_boot v4 stores the header before the ramdisk, DTB and table.
    with path.open("rb") as stream:
        header = stream.read(2128)
        if header[:8] != b"VNDRBOOT" or struct.unpack_from("<I", header, 8)[0] != 4:
            raise ValueError("Expected a vendor_boot v4 header")
        page = struct.unpack_from("<I", header, 12)[0]
        ramdisk = struct.unpack_from("<I", header, 24)[0]
        header_size, dtb_size = struct.unpack_from("<II", header, 2096)
        table_size, count, stride = struct.unpack_from("<III", header, 2112)
        if not page or header_size != 2128 or len(header) != header_size or (count, table_size, stride) != (1, 108, 108):
            raise ValueError("Expected the stock single-entry vendor_boot v4 layout")
        offset = sum((length + page - 1) // page * page for length in (header_size, ramdisk, dtb_size))
        stream.seek(offset)
        entry = stream.read(stride)
    if len(entry) != stride or struct.unpack_from("<III", entry) != (ramdisk, 0, 1):
        raise ValueError("The sole platform fragment must cover the complete vendor ramdisk")
    # Only the ramdisk size in the header and the payload size in its entry may differ.
    return header[:24] + header[28:], entry[4:]


def pack(args, tmp):
    audit = json.loads(args.audit.read_bytes())
    stock_image = tmp / "stock.img"
    with args.factory.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != audit["factory_sha256"]:
            raise ValueError("Factory ZIP differs from the stock boot audit")
        with zipfile.ZipFile(source) as archive:
            member = f"shiba-install-{audit['release']}/vendor_boot.img"
            with archive.open(member) as image, stock_image.open("xb") as output:
                shutil.copyfileobj(image, output)

    images = tmp / "images"
    images.mkdir()
    for name in ("boot", "init_boot", "vendor_boot"):
        destination = tmp / "two-platforms.img" if name == "vendor_boot" else images / (name + ".img")
        shutil.copyfile(args.candidate_dir / (name + ".img"), destination)
        if sha(destination) != audit["candidates"][name]["sha256"]:
            raise ValueError(f"{name} differs from the audited rehearsal")

    stock, rehearsal, repacked = (tmp / name for name in ("stock", "rehearsal", "repacked"))
    stock_args = unpack(stock_image, stock)
    platform_table(stock_args, [""])
    platform_table(unpack(tmp / "two-platforms.img", rehearsal), ["", "nixos_store"])
    for filename in ("vendor_ramdisk00", "bootconfig"):
        if (rehearsal / filename).read_bytes() != (stock / filename).read_bytes():
            raise ValueError(f"The rehearsal's {filename} differs from stock")

    original = subprocess.check_output(["lz4", "-dc", stock / "vendor_ramdisk00"])
    store = subprocess.check_output(["lz4", "-dc", rehearsal / "vendor_ramdisk01"])
    if not all(plain.startswith((b"070701", b"070702")) for plain in (original, store)):
        raise ValueError("Expected two newc archives")
    # The Linux initramfs format accepts successive CPIO archives on 4-byte boundaries.
    payload = original + bytes(-len(original) % 4) + store
    fragment = tmp / "platform.lz4"
    with fragment.open("xb") as output:
        subprocess.run(["lz4", "-l", "-12", "-c"], input=payload, stdout=output, check=True)
    new_args = stock_args.copy()
    new_args[new_args.index("--vendor_ramdisk_fragment") + 1] = str(fragment)
    vendor_image = images / "vendor_boot.img"
    subprocess.run(["mkbootimg", *new_args, "--vendor_boot", vendor_image], check=True)

    # Compare the entire argument vector, including board IDs, addresses and bootconfig path.
    expected = [v.replace(str(stock) + "/", str(repacked) + "/") for v in stock_args]
    if unpack(vendor_image, repacked) != expected:
        raise ValueError("Repacked stock vendor header or ramdisk table differs")
    if platform_metadata(stock_image) != platform_metadata(vendor_image):
        raise ValueError("Raw vendor header or platform entry metadata differs")
    if ((repacked / "bootconfig").read_bytes() != (stock / "bootconfig").read_bytes()
            or subprocess.check_output(["lz4", "-dc", repacked / "vendor_ramdisk00"]) != payload):
        raise ValueError("Repacked bootconfig or CPIO content differs")
    capacity = stock_image.stat().st_size
    limit = int(subprocess.check_output(["avbtool", "add_hash_footer", "--partition_size", str(capacity),
                                         "--calc_max_image_size"]))
    if vendor_image.stat().st_size > limit:
        raise ValueError("Combined vendor_boot exceeds the partition's AVB payload allowance")
    return images, {
        "release": audit["release"], "factory_sha256": audit["factory_sha256"],
        "platform_fragments": 1, "platform_name": "", "vendor_partition_bytes": capacity,
        "vendor_payload_limit": limit, "stock_cpio_sha256": hashlib.sha256(original).hexdigest(),
        "store_cpio_sha256": hashlib.sha256(store).hexdigest(),
        "vendor_boot_bytes": vendor_image.stat().st_size,
        "image_sha256": {image.stem: sha(image) for image in sorted(images.iterdir())},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--factory", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True, help="trusted shiba-stock-boot-audit JSON")
    parser.add_argument("--candidate-dir", type=Path, required=True, help="audited two-fragment v4 rehearsal")
    parser.add_argument("--output-dir", type=Path, required=True, help="new directory for three unsigned images")
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error("Choose a new output directory")
    with tempfile.TemporaryDirectory(dir=args.output_dir.parent) as tmp:
        images, report = pack(args, Path(tmp))
        # Reserve the name exclusively after verification. All files share a filesystem.
        args.output_dir.mkdir(mode=0o700)
        published = []
        try:
            for image in images.iterdir():
                link = args.output_dir / image.name
                link.hardlink_to(image)
                published.append(link)
        except OSError:
            for link in published:
                link.unlink()
            args.output_dir.rmdir()
            raise
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, struct.error, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"shiba-v4-platform-ramdisk: {exc}") from None
