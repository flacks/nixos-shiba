"""Actual GPT worker entry and core with modeled syscalls and RAM-only data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import runpy
import subprocess
import tempfile

SOURCES = (
    "tools/shiba-ufs-gpt-rollback.c", "tools/shiba-ufs-gpt-rollback-core.h",
    "tools/shiba-ufs-gpt-forward-core.h",
    "tools/shiba-ufs-gpt-repair-core.h", "tools/shiba-ufs-gpt-core.h",
    "tests/ufs-gpt-rollback-device.c", "tests/ufs-gpt-rollback-device.py",
    "tests/ufs-gpt-rollback.py", "tests/gpt-repair-fixtures.py", "tools/shiba_gpt_fixtures.py",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openssl-dev", type=Path, required=True)
    parser.add_argument("--openssl-lib", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--cc", default=os.environ.get("CC", "cc"))
    parser.add_argument("--legacy-red", action="store_true")
    parser.add_argument("--backup-marker-pilot", action="store_true")
    parser.add_argument("--forward", action="store_true")
    parser.add_argument("--primary-header-pilot", action="store_true")
    parser.add_argument("--primary-crc-pilot", action="store_true")
    args = parser.parse_args()
    if args.forward and (args.legacy_red or args.backup_marker_pilot):
        parser.error("The forward profile is exclusive")
    if args.primary_header_pilot and not args.forward:
        parser.error("The primary header pilot requires the forward profile")
    if args.primary_crc_pilot and not args.primary_header_pilot:
        parser.error("The primary CRC pilot requires the single-block pilot policy")
    root = Path(__file__).resolve().parents[1]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    record = {"kind": "gpt-rollback-production-adapter-model-v1", "legacy_red": args.legacy_red,
              "backup_marker_pilot": args.backup_marker_pilot,
              "accepted": False, "host_machine": platform.machine(), "device_actions": 0,
              "normalization": "Only recorded source and temporary prefixes are replaced; executed argv is unchanged.",
              "source_files": {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in SOURCES}}
    if args.forward:
        record["kind"] = "gpt-forward-production-adapter-model-v1"
    if args.primary_header_pilot:
        record["kind"] = "gpt-primary-header-pilot-adapter-model-v1"
    if args.primary_crc_pilot:
        record["kind"] = "gpt-primary-crc-pilot-adapter-model-v1"
    snapshots = runpy.run_path(str(root / "tests/ufs-gpt-rollback.py"))["fixture"](
        widen_first=args.forward, primary_crc_pilot=args.primary_crc_pilot,
    )
    if len(snapshots) != 90112:
        raise ValueError("Public fixture must contain exactly four fixed archive spans")
    record["public_fixture_sha256"] = hashlib.sha256(snapshots).hexdigest()
    with tempfile.TemporaryDirectory(prefix="gpt-rollback-adapter-") as temporary:
        folder = Path(temporary)

        def normalize(value):
            return value.replace(str(folder), "<temporary>").replace(str(root), "<source>")

        compiler = subprocess.run([args.cc, "-dumpmachine"], capture_output=True, text=True, timeout=10)
        record["compiler_target"] = compiler.stdout.strip()
        expected = "aarch64" if platform.machine() == "aarch64" else "x86_64"
        if compiler.returncode or not compiler.stdout.startswith(expected):
            raise ValueError("Native compiler required; no local ARM/cross binary execution")
        flags = [args.cc, "-std=c11", "-Wall", "-Wextra", "-Wformat=2", "-Werror", "-O2", "-g",
                 "-D_FORTIFY_SOURCE=3", "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                 "-I" + str(args.openssl_dev / "include")]
        if args.backup_marker_pilot:
            flags.append("-DGPT_ROLLBACK_BACKUP_MARKER_PILOT")
        if args.forward:
            flags.append("-DGPT_HEADER_FIRST_DEVICE")
        if args.primary_header_pilot:
            flags.append("-DGPT_FORWARD_PRIMARY_HEADER_PILOT")
        if args.primary_crc_pilot:
            flags.append("-DGPT_FORWARD_PRIMARY_CRC_PILOT")
        libraries = ["-L" + str(args.openssl_lib / "lib"), "-Wl,-rpath," + str(args.openssl_lib / "lib"), "-lcrypto"]
        pins = folder / "public-pins.h"
        parts = [snapshots[:24576], snapshots[24576:45056], snapshots[45056:69632], snapshots[69632:]]
        names = ("ORIGINAL_PRIMARY", "ORIGINAL_BACKUP", "PROPOSED_PRIMARY", "PROPOSED_BACKUP")
        pins.write_text("".join('#define GPT_ROLLBACK_' + name + '_SHA256 "' + hashlib.sha256(part).hexdigest() + '"\n'
                                for name, part in zip(names, parts)))
        binary = folder / "adapter"
        extra = ["-DGPT_ROLLBACK_LEGACY_RED=1"] if args.legacy_red else ["-include", str(pins)]
        command = [*flags, *extra, str(root / "tests/ufs-gpt-rollback-device.c"), *libraries, "-o", str(binary)]
        compiled = subprocess.run(command, capture_output=True, text=True, timeout=60)
        record["compile"] = dict(argv=[normalize(x) for x in command], returncode=compiled.returncode,
                                 stdout=normalize(compiled.stdout), stderr=normalize(compiled.stderr))
        if compiled.returncode == 0:
            completed = subprocess.run([str(binary)], input=snapshots, capture_output=True, timeout=30)
            record["model"] = dict(returncode=completed.returncode, stdout=normalize(completed.stdout.decode()),
                                   stderr=normalize(completed.stderr.decode()))
            record["accepted"] = completed.returncode == 0
        if record["accepted"] and not args.legacy_red:
            production = folder / "worker-unbound"
            command = [*flags, str(root / "tools/shiba-ufs-gpt-rollback.c"), *libraries, "-o", str(production)]
            compiled = subprocess.run(command, capture_output=True, text=True, timeout=60)
            record["production_compile"] = dict(argv=[normalize(x) for x in command], returncode=compiled.returncode,
                                                stdout=normalize(compiled.stdout), stderr=normalize(compiled.stderr))
            record["accepted"] = compiled.returncode == 0
            record["unbound_entries"] = []
            if compiled.returncode == 0:
                roles = ("primary", "backup", "verify")
                if args.forward:
                    roles = ("widen-primary" if args.primary_header_pilot else "apply",)
                if args.primary_crc_pilot:
                    roles = ("invalidate-primary-crc",)
                for role in roles:
                    result = subprocess.run([str(production), role], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
                    value = json.loads(result.stdout)
                    if (result.returncode != 1 or result.stderr or value["gate"] != "bindings" or value["sg_io_calls"] or
                            value["accepted"] is not False or value["quarantine_required"] is not True):
                        raise ValueError("Default builds must refuse before device access")
                    record["unbound_entries"].append(value)
    raw = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(args.evidence, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"accepted": record["accepted"], "sha256": hashlib.sha256(raw).hexdigest()}))
    return 0 if record["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
