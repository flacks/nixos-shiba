"""Build the actual rollback core and drive public in-memory GPT fixtures."""
import argparse
import json
from pathlib import Path
import resource
import runpy
import struct
import subprocess
import tempfile
import uuid
import zlib

ROOT = Path(__file__).resolve().parents[1]
BLOCK_BYTES = 4096


def fixture(*, widen_first=False, primary_crc_pilot=False):
    primary, backup = runpy.run_path(str(ROOT / "tests/gpt-repair-fixtures.py"))["base_pair"]()
    if primary_crc_pilot:
        damaged = bytearray(primary)
        damaged[BLOCK_BYTES + 16] ^= 1
        return primary + backup + damaged + backup
    table = bytearray(primary[8192:])
    original_crc = zlib.crc32(table)
    # This synthetic root GUID gives the widened and resized tables the same CRC.
    root_id = ("aaaaaaaa-bbbb-4ccc-8ddd-eeeed1baeec4" if widen_first else
               "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee")
    struct.pack_into("<Q", table, 33 * 128 + 40, 10838501)
    table[34 * 128:35 * 128] = struct.pack(
        "<16s16sQQQ72s", uuid.UUID("ca7d7ccb-63ed-4c53-861c-1742536059cc").bytes_le,
        uuid.UUID(root_id).bytes_le, 10838528, 62436346,
        0, "nixos-root".encode("utf-16-le"),
    )
    table_crc = zlib.crc32(table)
    assert (table_crc == original_crc) == widen_first
    expanded = []
    for copy, header, start in ((primary, 4096, 8192), (backup, 16384, 0)):
        image = bytearray(copy)
        image[start:start + len(table)] = table
        struct.pack_into("<I", image, header + 80, 128)
        struct.pack_into("<I", image, header + 88, table_crc)
        struct.pack_into("<I", image, header + 16, 0)
        struct.pack_into("<I", image, header + 16, zlib.crc32(image[header:header + 92]))
        expanded.append(bytes(image))
    return primary + backup + b"".join(expanded)


def include_kernel_policy(kernel, destination):
    helpers = runpy.run_path(str(ROOT / "tests/ufs-gpt-repair-policy.py"))
    header = (kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
    kconfig = (kernel / "include/linux/kconfig.h").read_text()
    (destination / "kernel-kconfig.h").write_text(
        kconfig.replace("#include <generated/autoconf.h>", "")
    )
    prefix = helpers["PREFIX"]
    for name in ("SHIBA_UFS_GPT_REPAIR_TEST", "SHIBA_UFS_GPT_ROLLBACK_TEST",
                 "SHIBA_UFS_READ_ONLY", "SHIBA_UFS_HANDOFF", "SCSI_UFSHCD"):
        prefix += f"\n#define CONFIG_{name} 1"
    policy = helpers["region"](header, helpers["POLICY_START"], helpers["POLICY_END"])
    (destination / "rollback-policy-under-test.h").write_text(prefix + "\n" + policy)


def compile_model(output, openssl_dev, openssl_lib, *, legacy=False, kernel=None):
    flags = ["-DTEST_ORIGINAL_REPAIR"] if legacy else []
    if kernel is not None:
        include_kernel_policy(kernel, output.parent)
        flags += ["-DTEST_KERNEL_ADMISSION", "-I" + str(output.parent)]
    libraries = openssl_lib / "lib"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1",
                    "-fsanitize=undefined", "-fno-sanitize-recover=undefined", *flags,
                    "-I" + str(openssl_dev / "include"), str(ROOT / "tests/ufs-gpt-rollback.c"),
                    "-L" + str(libraries), "-Wl,-rpath," + str(libraries), "-lcrypto",
                    "-o", str(output)], check=True, timeout=60)


def run_model(binary, snapshots, *, widen_first=False):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    command = [str(binary), "--widen-first"] if widen_first else [str(binary)]
    return subprocess.run(command, input=snapshots, capture_output=True, timeout=60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openssl-dev", type=Path, required=True)
    parser.add_argument("--openssl-lib", type=Path, required=True)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--kernel", type=Path)
    parser.add_argument("--legacy-red", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="shiba-gpt-rollback-") as temporary:
        binary = Path(temporary) / "model"
        compile_model(binary, args.openssl_dev, args.openssl_lib,
                      legacy=args.legacy_red, kernel=args.kernel)
        result = run_model(binary, fixture())
        widened = None if args.legacy_red else run_model(
            binary, fixture(widen_first=True), widen_first=True,
        )
    record = {"legacy_control": args.legacy_red, "actual_kernel_admissions": args.kernel is not None,
              "returncode": result.returncode,
              "stdout": result.stdout.decode(), "stderr": result.stderr.decode()}
    if widened is not None:
        record["widen_first"] = {"returncode": widened.returncode,
                                 "stdout": widened.stdout.decode(), "stderr": widened.stderr.decode()}
    if args.evidence:
        with args.evidence.open("x") as stream:
            json.dump(record, stream, indent=2)
            stream.write("\n")
    print(json.dumps(record))
    return 0 if result.returncode == 0 and (widened is None or widened.returncode == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
