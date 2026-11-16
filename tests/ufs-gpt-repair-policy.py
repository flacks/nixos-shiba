"""Compile actual kernel GPT repair policy against bounded host C controls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import tempfile

POLICY_START = "/* Bounded repair GPT experiment. */"
POLICY_END = "/* End repair GPT experiment. */"
TRANSPORT_START = "/* Repair GPT transport state. */"
TRANSPORT_END = "/* End repair GPT transport state. */"
CONFIG_FLAGS = (
    "SHIBA_UFS_GPT_REPAIR_TEST",
    "SHIBA_UFS_GPT_TEST",
    "SHIBA_UFS_READ_ONLY",
    "SHIBA_UFS_HANDOFF",
    "SCSI_UFSHCD",
    "SHIBA_UFS_PREFIX_WRITE_TEST",
    "SHIBA_UFS_BLOCK_WRITE_TEST",
    "SHIBA_UFS_FILESYSTEM_TEST",
    "SHIBA_UFS_IMAGE_RESTORE_TEST",
    "SHIBA_UFS_ROOT_WRITE",
)
PREFIX = """#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint64_t u64;
#include "kernel-kconfig.h"
#define DMA_TO_DEVICE 1
#define DMA_NONE 3
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
"""


def region(source, start, end, *, optional=False):
    found = re.search(re.escape(start) + ".*?" + re.escape(end), source, re.S)
    if found is None:
        if optional:
            return ""
        raise ValueError("Missing actual kernel source boundary: " + start)
    return found.group()


def function(source, name):
    pattern = (r"(?m)^(?:static\s+)?(?:inline\s+)?(?:bool|int|ssize_t|enum\s+\w+)\s+"
               + re.escape(name) + r"\([^;{}]*\)\s*\{.*?^\}")
    found = re.search(pattern, source, re.S)
    if found is None:
        raise ValueError("Missing actual kernel function: " + name)
    return found.group()


def compile_controls(kernel, kind, generated, variants, evidence):
    kernel = kernel.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    record = {
        "kind": "shiba-gpt-repair-" + kind + "-host-C-v1",
        "source_files": {},
        "variants": [],
        "normalization": (
            "Recorded kernel/source/temp prefixes only become <kernel>/<source>/<temporary>; "
            "real compiler and executable argv are unchanged."
        ),
        "limits": "Actual extracted C; kernel object adapters are modeled; no device or live-kernel action.",
    }
    for name in (
        "include/linux/soc/samsung/shiba-ufs.h",
        "drivers/ufs/core/ufshcd.c",
        "drivers/scsi/sd.c",
        "drivers/soc/samsung/Kconfig",
        "include/linux/kconfig.h",
    ):
        record["source_files"]["kernel/" + name] = hashlib.sha256((kernel / name).read_bytes()).hexdigest()
    for scope in ("policy", "grant", "routing"):
        for suffix in ("c", "py"):
            name = f"tests/ufs-gpt-repair-{scope}.{suffix}"
            path = root / name
            if path.is_file():
                record["source_files"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="shiba-gpt-repair-" + kind + "-") as temporary:
        folder = Path(temporary)
        headers = generated if isinstance(generated, dict) else {"under-test.h": generated}
        for name, content in headers.items():
            (folder / name).write_text(content)
        (folder / "generated").mkdir()
        (folder / "generated/autoconf.h").write_text("/* Model flags are supplied by compiler argv. */\n")
        (folder / "kernel-kconfig.h").write_bytes((kernel / "include/linux/kconfig.h").read_bytes())

        def normalize(value):
            return value.replace(str(folder), "<temporary>").replace(str(kernel), "<kernel>").replace(
                str(root), "<source>"
            )

        for label, flags in variants:
            output = folder / label
            command = [
                os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                "-Wno-unused-parameter", "-O1", "-g", "-fsanitize=undefined",
                "-fno-sanitize-recover=undefined",
                "-I" + str(folder),
            ]
            command += [f"-DCONFIG_{key}={value}" for key, value in flags.items()]
            command += [str(root / ("tests/ufs-gpt-repair-" + kind + ".c")), "-o", str(output)]
            compiled = subprocess.run(command, capture_output=True, text=True, timeout=30)
            item = {
                "name": label,
                "compile": {
                    "argv": [normalize(value) for value in command],
                    "returncode": compiled.returncode,
                    "stdout": normalize(compiled.stdout),
                    "stderr": normalize(compiled.stderr),
                },
            }
            if not compiled.returncode:
                result = subprocess.run([str(output)], capture_output=True, text=True, timeout=10)
                item["model"] = {
                    "returncode": result.returncode,
                    "stdout": normalize(result.stdout),
                    "stderr": normalize(result.stderr),
                }
            record["variants"].append(item)
        record["passed"] = all(
            item["compile"]["returncode"] == 0 and item.get("model", {}).get("returncode") == 0
            for item in record["variants"]
        )
    if evidence:
        with evidence.open("x") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
    print(json.dumps(record, sort_keys=True))
    return 0 if record["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    header = (args.kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
    old = region(header, "/* Bounded original GPT experiment. */", "/* End original GPT experiment. */")
    repair = region(header, POLICY_START, POLICY_END, optional=True)
    active = {"SHIBA_UFS_GPT_REPAIR_TEST": 1, "SHIBA_UFS_READ_ONLY": 1,
              "SHIBA_UFS_HANDOFF": 1, "SCSI_UFSHCD": 1}
    variants = [("repair", active)] if repair else [("old-policy-red", {"SHIBA_UFS_GPT_TEST": 1})]
    if repair:
        for flag in CONFIG_FLAGS:
            invalid = dict(active)
            invalid[flag] = 0 if flag in active else 1
            variants.append(("invalid-" + flag.lower(), invalid))
        module = dict(active)
        del module["SCSI_UFSHCD"]
        module["SCSI_UFSHCD_MODULE"] = 1
        variants.append(("module-only-ufs", module))
        variants = [(name, {**flags, "REPAIR_EXPECT_ACTIVE": int(name == "repair")})
                    for name, flags in variants]
    generated = PREFIX + old + "\n#define HAVE_REPAIR " + str(int(bool(repair))) + "\n" + repair
    return compile_controls(args.kernel, "policy", generated, variants, args.evidence)


if __name__ == "__main__":
    raise SystemExit(main())
