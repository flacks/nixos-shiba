"""Boot the packed Pixel 8 ramdisk fragments with a generic arm64 QEMU kernel."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import zipfile


MOBILE = b"* Mobile NixOS stage-1 *"
MISSING_INIT = b"Failed to execute /init (error -2)"


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unpack(image, directory):
    result = subprocess.check_output(["unpack_bootimg", "--boot_img", image, "--out", directory,
                                      "--format=mkbootimg", "-0"])
    if not result.endswith(b"\0"):
        raise ValueError("Incomplete boot image arguments")
    return result[:-1].decode().split("\0")


def values(args, flag):
    return [args[i + 1] for i, value in enumerate(args) if value == flag]


def fragments(args, tmp, report):
    with args.factory.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != report["factory_sha256"]:
            raise ValueError("Factory ZIP differs from the stock boot audit")
        with zipfile.ZipFile(stream) as factory:
            for name in ("vendor_boot.img", "vendor_kernel_boot.img"):
                member = f"shiba-install-{report['release']}/{name}"
                with factory.open(member) as source, (tmp / name).open("xb") as output:
                    shutil.copyfileobj(source, output)
    stock = tmp / "vendor-kernel"
    stock_args = unpack(tmp / "vendor_kernel_boot.img", stock)
    original = tmp / "stock-platform"
    original_args = unpack(tmp / "vendor_boot.img", original)
    if values(original_args, "--ramdisk_name") != [""] or values(original_args, "--ramdisk_type") != ["1"]:
        raise ValueError("Expected one stock vendor_boot platform fragment")
    parts = {"stock-platform": original / "vendor_ramdisk00", "vendor-kernel": stock / "vendor_ramdisk00",
             "generic": tmp / "init_boot/ramdisk"}
    for name in ("vendor_boot", "init_boot"):
        candidate = args.candidate_dir / (name + ".img")
        if file_hash(candidate) != report["candidates"][name]["sha256"]:
            raise ValueError(f"{name} differs from the audited candidate")
        decoded = unpack(candidate, tmp / name)
        if values(decoded, "--header_version") != ["4"]:
            raise ValueError(f"Expected v4 {name}")
        if name == "vendor_boot":
            names = values(decoded, "--ramdisk_name")
            if names not in ([""], ["", "nixos_store"]) or values(decoded, "--ramdisk_type") != ["1"] * len(names):
                raise ValueError("Unexpected candidate vendor_boot platform table")
            if len(names) == 2:
                if file_hash(tmp / name / "vendor_ramdisk00") != file_hash(parts["stock-platform"]):
                    raise ValueError("Two-fragment candidate differs from the original stock platform")
                parts["store"] = tmp / name / "vendor_ramdisk01"
            else:
                parts["platform-with-store"] = tmp / name / "vendor_ramdisk00"
    if values(stock_args, "--header_version") != ["4"] or values(stock_args, "--ramdisk_type") != ["1"]:
        raise ValueError("Expected one stock vendor_kernel_boot platform fragment")
    return parts


def boot(args, archive, name):
    log = args.output_dir / (name + ".log")
    command = [
        "qemu-system-aarch64", "-machine", "virt,accel=tcg,gic-version=3", "-cpu", "cortex-a76",
        "-smp", "2", "-m", "1024", "-nodefaults", "-nic", "none", "-display", "none",
        "-serial", "stdio", "-monitor", "none", "-no-reboot", "-kernel", args.vm_kernel,
        "-initrd", archive, "-append", "console=ttyAMA0 rdinit=/init panic=0 loglevel=7",
    ]
    expected = MISSING_INIT if name == "missing-store" else MOBILE
    with log.open("xb") as serial, subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=serial,
                                                    stderr=subprocess.STDOUT) as guest:
        try:
            deadline = time.monotonic() + 60
            while guest.poll() is None and time.monotonic() < deadline:
                text = log.read_bytes()
                if expected in text or b"Kernel panic" in text:
                    break
                time.sleep(0.25)
        finally:
            if guest.poll() is None:
                guest.terminate()
                try:
                    guest.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    guest.kill()
                    guest.wait()
    console = log.read_bytes()
    reached = MOBILE in console
    missing = MISSING_INIT in console
    passed = (missing and not reached) if name == "missing-store" else (reached and not missing)
    return {"mobile_stage_1_banner": reached, "missing_init_interpreter": missing, "passed": passed,
            "serial_sha256": hashlib.sha256(console).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--factory", required=True, type=Path)
    parser.add_argument("--audit", required=True, type=Path, help="JSON from shiba-stock-boot-audit with candidates")
    parser.add_argument("--candidate-dir", required=True, type=Path)
    parser.add_argument("--vm-kernel", required=True, type=Path, help="arm64 Image with PL011 and LZ4 initramfs support")
    parser.add_argument("--output-dir", required=True, type=Path, help="new directory for serial logs and results")
    args = parser.parse_args()
    trusted = json.loads(args.audit.read_bytes())
    args.output_dir.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        parts = fragments(args, tmp, trusted)
        results = {}
        platform = ["stock-platform", "store"] if "store" in parts else ["platform-with-store"]
        orders = {
            "vendor-first": [*platform, "vendor-kernel", "generic"],
            "vendor-kernel-first": ["vendor-kernel", *platform, "generic"],
            "missing-store": ["stock-platform", "vendor-kernel", "generic"],
        }
        for name, order in orders.items():
            archive = tmp / "initramfs"
            with archive.open("wb") as output:
                for part in order:
                    with parts[part].open("rb") as source:
                        shutil.copyfileobj(source, output)
            results[name] = {**boot(args, archive, name), "order": list(order),
                             "initramfs_sha256": file_hash(archive)}
        summary = {"cases": results, "release": trusted["release"], "vm_kernel_sha256": file_hash(args.vm_kernel),
                   "vendor_boot_sha256": trusted["candidates"]["vendor_boot"]["sha256"],
                   "fragment_sha256": {name: file_hash(path) for name, path in parts.items()},
                   "qemu": subprocess.check_output(["qemu-system-aarch64", "--version"], text=True).splitlines()[0]}
    (args.output_dir / "result.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    for name, result in results.items():
        print(f"{name}: {'pass' if result['passed'] else 'fail'}")
    if not all(result["passed"] for result in results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
