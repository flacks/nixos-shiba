"""Build Shiba v4 boot images using a verified factory release and Mobile NixOS."""

import argparse
import hashlib
import json
import lzma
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


def rehearsal_store(args, audit, tmp, stock, images):
    for name in ("boot", "init_boot", "vendor_boot"):
        destination = tmp / "two-platforms.img" if name == "vendor_boot" else images / (name + ".img")
        shutil.copyfile(args.candidate_dir / (name + ".img"), destination)
        if sha(destination) != audit["candidates"][name]["sha256"]:
            raise ValueError(f"{name} differs from the audited rehearsal")

    rehearsal = tmp / "rehearsal"
    platform_table(unpack(tmp / "two-platforms.img", rehearsal), ["", "nixos_store"])
    for filename in ("vendor_ramdisk00", "bootconfig"):
        if (rehearsal / filename).read_bytes() != (stock / filename).read_bytes():
            raise ValueError(f"The rehearsal's {filename} differs from stock")

    return subprocess.check_output(["lz4", "-dc", rehearsal / "vendor_ramdisk01"])


def one(args, flag):
    found = values(args, flag)
    if len(found) != 1:
        raise ValueError(f"Expected one {flag} in the Android image arguments")
    return found[0]


def capacity_limit(stock):
    return int(subprocess.check_output(["avbtool", "add_hash_footer", "--partition_size", str(stock.stat().st_size),
                                        "--calc_max_image_size"]))


def pack_android(stock, image, tmp, replacements):
    source = tmp / (image.stem + "-stock")
    args = unpack(stock, source)
    if one(args, "--header_version") != "4":
        raise ValueError(f"Expected v4 stock {image.name}")
    for flag, value in replacements.items():
        one(args, flag)
        args[args.index(flag) + 1] = str(value)
    subprocess.run(["mkbootimg", *args, "--output", image], check=True)
    decoded = tmp / (image.stem + "-check")
    actual = unpack(image, decoded)
    expected = args.copy()
    for flag in ("--kernel", "--ramdisk"):
        destination = decoded / flag[2:]
        if sha(destination) != sha(Path(one(args, flag))):
            raise ValueError(f"{image.name} changed its {flag[2:]} during repacking")
        expected[expected.index(flag) + 1] = str(destination)
    if actual != expected or image.stat().st_size > capacity_limit(stock):
        raise ValueError(f"Repacked {image.name} differs in header fields or exceeds capacity")


def mobile_store(args, tmp, stock, images):
    from shiba_mobile_ramdisk import check_backup_path, read_archive, split_mobile

    mobile_image = tmp / "mobile.img"
    shutil.copyfile(args.mobile_boot, mobile_image)
    if sha(mobile_image) != args.mobile_sha256:
        raise ValueError("Mobile boot image differs from its expected SHA-256")
    mobile = tmp / "mobile"
    mobile_args = unpack(mobile_image, mobile)
    if one(mobile_args, "--header_version") != "2":
        raise ValueError("Expected a Mobile NixOS v2 RAM boot image")
    for flag in ("--second", "--recovery_dtbo"):
        if any(Path(filename).stat().st_size for filename in values(mobile_args, flag)):
            raise ValueError(f"Unsupported nonempty v2 {flag} payload")

    vendor_kernel = tmp / "vendor-kernel"
    kernel_args = unpack(tmp / "vendor_kernel_boot.img", vendor_kernel)
    platform_table(kernel_args, [""])
    bundle_sha256 = sha(mobile / "dtb")
    if bundle_sha256 != sha(vendor_kernel / "dtb"):
        raise ValueError("Mobile and factory SoC DTB bundles differ")
    for directory in (stock, vendor_kernel):
        plain = subprocess.check_output(["lz4", "-dc", directory / "vendor_ramdisk00"])
        names, _ = read_archive(plain)
        check_backup_path(names)
    initrd = lzma.decompress((mobile / "ramdisk").read_bytes(), format=lzma.FORMAT_XZ)
    generic, store, report = split_mobile(initrd)
    early = tmp / "generic.lz4"
    with early.open("xb") as output:
        subprocess.run(["lz4", "-l", "-12", "-c"], input=generic, stdout=output, check=True)
    pack_android(tmp / "boot.img", images / "boot.img", tmp,
                 {"--kernel": mobile / "kernel", "--cmdline": one(mobile_args, "--cmdline")})
    pack_android(tmp / "init_boot.img", images / "init_boot.img", tmp, {"--ramdisk": early})
    return store, {**report, "mobile_sha256": args.mobile_sha256, "dtb_bundle_sha256": bundle_sha256}


def pack(args, tmp):
    audit = json.loads(args.audit.read_bytes())
    members = ["vendor_boot"]
    if args.mobile_boot:
        members.extend(("boot", "init_boot", "vendor_kernel_boot"))
    with args.factory.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != audit["factory_sha256"]:
            raise ValueError("Factory ZIP differs from the stock boot audit")
        with zipfile.ZipFile(source) as archive:
            for name in members:
                member = f"shiba-install-{audit['release']}/{name}.img"
                with archive.open(member) as image, (tmp / (name + ".img")).open("xb") as output:
                    shutil.copyfileobj(image, output)

    images = tmp / "images"
    images.mkdir(mode=0o700)
    stock_image = tmp / "vendor_boot.img"
    stock, repacked = tmp / "stock", tmp / "repacked"
    stock_args = unpack(stock_image, stock)
    platform_table(stock_args, [""])
    extra = {}
    if args.mobile_boot:
        store, extra = mobile_store(args, tmp, stock, images)
    else:
        store = rehearsal_store(args, audit, tmp, stock, images)
    original = subprocess.check_output(["lz4", "-dc", stock / "vendor_ramdisk00"])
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
    limit = capacity_limit(stock_image)
    if vendor_image.stat().st_size > limit:
        raise ValueError("Combined vendor_boot exceeds the partition's AVB payload allowance")
    return images, {
        "release": audit["release"], "factory_sha256": audit["factory_sha256"],
        "platform_fragments": 1, "platform_name": "", "vendor_partition_bytes": capacity,
        "vendor_payload_limit": limit, "stock_cpio_sha256": hashlib.sha256(original).hexdigest(),
        "store_cpio_sha256": hashlib.sha256(store).hexdigest(),
        "vendor_boot_bytes": vendor_image.stat().st_size,
        "image_sha256": {image.stem: sha(image) for image in sorted(images.iterdir())}, **extra,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--factory", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True, help="trusted shiba-stock-boot-audit JSON")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--candidate-dir", type=Path, help="audited two-fragment v4 rehearsal")
    source.add_argument("--mobile-boot", type=Path, help="qualified v2 Mobile NixOS RAM boot image")
    parser.add_argument("--mobile-sha256", type=str.lower, help="expected digest of --mobile-boot")
    parser.add_argument("--output-dir", type=Path, required=True, help="new directory for three unsigned images")
    args = parser.parse_args()
    if bool(args.mobile_boot) != bool(args.mobile_sha256):
        parser.error("--mobile-boot and --mobile-sha256 must be supplied together")
    if args.output_dir.exists():
        parser.error("Choose a new output directory")
    with tempfile.TemporaryDirectory(dir=args.output_dir.parent) as tmp:
        images, report = pack(args, Path(tmp))
        # Publish the complete directory with one same-filesystem, no-replace rename.
        subprocess.run(["mv", "--no-copy", "--update=none-fail", "-T", "--", images, args.output_dir], check=True)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, lzma.LZMAError, struct.error, zipfile.BadZipFile,
            subprocess.CalledProcessError) as exc:
        raise SystemExit(f"shiba-v4-platform-ramdisk: {exc}") from None
