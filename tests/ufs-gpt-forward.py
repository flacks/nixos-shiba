"""Run the header-first transaction and kernel admission against GPT snapshots in RAM."""
import argparse
import os
from pathlib import Path
import re
import resource
import runpy
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PAIR_BYTES = 45056


def fixture(*, primary_crc_pilot=False):
    build = runpy.run_path(str(ROOT / "tests/ufs-gpt-rollback.py"))["fixture"]
    if primary_crc_pilot:
        return build(primary_crc_pilot=True) + build(widen_first=True)[PAIR_BYTES:]
    return build(widen_first=True) + build()[PAIR_BYTES:]


def run(kernel, openssl_dev, openssl_lib, snapshots, *, primary_header_pilot=False,
        primary_crc_pilot=False):
    header = (kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
    policy = re.search(r"/\* Bounded original GPT experiment\. \*/.*?/\* End original GPT experiment\. \*/",
                       header, re.S)
    if not policy:
        raise ValueError("Missing bounded GPT policy in the selected kernel")
    with tempfile.TemporaryDirectory(prefix="shiba-gpt-header-first-") as temporary:
        folder = Path(temporary)
        (folder / "forward-policy.h").write_text("""#include <stdbool.h>
#include <stdint.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_UFS_GPT_TEST 1
#define CONFIG_SHIBA_UFS_GPT_HEADER_FIRST 1
#define DMA_TO_DEVICE 1
#define DMA_NONE 3
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
""" + f"#define CONFIG_SHIBA_UFS_GPT_PRIMARY_HEADER_PILOT {int(primary_header_pilot)}\n"
            + policy.group())
        binary = folder / "transaction"
        libraries = openssl_lib / "lib"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-O1", "-g", "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                        "-I" + str(folder), "-I" + str(openssl_dev / "include"),
                        *(["-DGPT_FORWARD_PRIMARY_HEADER_PILOT"] if primary_header_pilot else []),
                        *(["-DGPT_FORWARD_PRIMARY_CRC_PILOT"] if primary_crc_pilot else []),
                        str(ROOT / "tests/ufs-gpt-forward.c"), "-L" + str(libraries),
                        "-Wl,-rpath," + str(libraries), "-lcrypto", "-o", str(binary)],
                       check=True, timeout=60)
        return subprocess.run([str(binary)], input=snapshots, capture_output=True, timeout=30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True, type=Path)
    parser.add_argument("--openssl-dev", required=True, type=Path)
    parser.add_argument("--openssl-lib", required=True, type=Path)
    parser.add_argument("--primary-header-pilot", action="store_true")
    parser.add_argument("--primary-crc-pilot", action="store_true")
    args = parser.parse_args()
    if args.primary_crc_pilot and not args.primary_header_pilot:
        parser.error("The primary CRC pilot requires the single-block pilot policy")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    result = run(args.kernel, args.openssl_dev, args.openssl_lib,
                 fixture(primary_crc_pilot=args.primary_crc_pilot),
                 primary_header_pilot=args.primary_header_pilot, primary_crc_pilot=args.primary_crc_pilot)
    if result.stderr:
        print(result.stderr.decode(), end="", file=sys.stderr)
    print(result.stdout.decode(), end="")
    return 0 if result.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
