"""Compile the exact kernel GPT predicate using a native host C compiler only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import resource
import struct
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
POLICY_START = "/* Bounded repair GPT experiment. */"
POLICY_END = "/* End repair GPT experiment. */"
PREFIX = """#include <stdbool.h>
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


def region(source, start, end):
    matches = list(re.finditer(re.escape(start) + ".*?" + re.escape(end), source, re.S))
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous actual source region: " + start)
    return matches[0].group()


def function(source, name):
    match = re.search(r"(?m)^(?:static\s+)?(?:inline\s+)?(?:bool|int|ssize_t|enum\s+\w+)\s+"
                      + re.escape(name) + r"\([^;{}]*\)\s*\{.*?^\}", source, re.S)
    if match is None:
        raise ValueError("Missing actual function: " + name)
    return match.group()


def compile_controls(kernel, kind, headers, variants, evidence):
    root = Path(__file__).resolve().parents[1]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    record = {"kind": "shiba-gpt-rollback-" + kind + "-host-C-v1", "variants": [],
              "machine": platform.machine(), "source_files": {},
              "limits": "Actual extracted C; OF/block/locking adapters are modeled. No kernel, device, root or network action."}
    for name in ("include/linux/soc/samsung/shiba-ufs.h", "drivers/scsi/sd.c",
                 "drivers/ufs/core/ufshcd.c", "drivers/soc/samsung/Kconfig",
                 "drivers/soc/samsung/shiba-ufs-handoff.c", "drivers/of/dynamic.c", "include/linux/kconfig.h"):
        record["source_files"]["kernel/" + name] = hashlib.sha256((kernel / name).read_bytes()).hexdigest()
    for dependency in ("policy", "grant"):
        for suffix in ("c", "py"):
            path = root / ("tests/ufs-gpt-rollback-" + dependency + "." + suffix)
            record["source_files"][str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="shiba-gpt-rollback-" + kind + "-") as temporary:
        folder = Path(temporary)
        (folder / "generated").mkdir()
        (folder / "generated/autoconf.h").write_text("/* Synthetic flags from compiler argv. */\n")
        (folder / "kernel-kconfig.h").write_bytes((kernel / "include/linux/kconfig.h").read_bytes())
        for name, body in headers.items():
            (folder / name).write_text(body)
        def normalized(value):
            return value.replace(str(folder), "<temporary>").replace(str(kernel), "<kernel>").replace(str(root), "<source>")
        for name, flags in variants:
            binary = folder / name
            argv = [os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", "-O1", "-g", "-fsanitize=undefined",
                    "-fno-sanitize-recover=undefined", "-I" + str(folder)]
            argv += ["-DCONFIG_" + key + "=" + str(value) for key, value in flags.items()]
            argv += [str(root / ("tests/ufs-gpt-rollback-" + kind + ".c")), "-o", str(binary)]
            result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
            item = {"name": name, "compile": {"argv": [normalized(x) for x in argv],
                    "returncode": result.returncode, "stdout": normalized(result.stdout), "stderr": normalized(result.stderr)}}
            if result.returncode == 0:
                raw = binary.read_bytes()
                expected = {"x86_64": 62, "aarch64": 183}.get(platform.machine())
                if raw[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", raw, 18)[0] != expected:
                    raise ValueError("Refuse non-native executable; never execute an ARM binary on x86")
                result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10)
                item["model"] = {"returncode": result.returncode, "stdout": normalized(result.stdout),
                                 "stderr": normalized(result.stderr), "elf_machine": expected}
            record["variants"].append(item)
    record["passed"] = all(x["compile"]["returncode"] == 0 and not x["compile"]["stdout"] and
                           not x["compile"]["stderr"] and x.get("model", {}).get("returncode") == 0 and
                           not x["model"]["stderr"] for x in record["variants"])
    if evidence:
        with evidence.open("x") as stream:
            json.dump(record, stream, sort_keys=True, indent=2); stream.write("\n")
        evidence.chmod(0o400)
    print(json.dumps({"kind":record["kind"],"passed":record["passed"],"variants":[
        {"name":v["name"],"compile":v["compile"]["returncode"],"model":v.get("model",{}).get("returncode"),
         "stdout":v.get("model",{}).get("stdout"),"stderr":v["compile"]["stderr"] or v.get("model",{}).get("stderr")}
        for v in record["variants"]]},sort_keys=True))
    return 0 if record["passed"] else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kernel", required=True, type=Path)
    p.add_argument("--evidence", type=Path)
    args = p.parse_args()
    source = (args.kernel / "include/linux/soc/samsung/shiba-ufs.h").read_text()
    generated = PREFIX + region(source, POLICY_START, POLICY_END)
    active = {"SHIBA_UFS_GPT_REPAIR_TEST": 1, "SHIBA_UFS_READ_ONLY": 1,
              "SHIBA_UFS_HANDOFF": 1, "SCSI_UFSHCD": 1}
    variants=[("rollback",{**active,"SHIBA_UFS_GPT_ROLLBACK_TEST":1}),
              ("legacy",{**active,"SHIBA_UFS_GPT_ROLLBACK_TEST":0})]
    for flag in (*active,"SHIBA_UFS_GPT_TEST","SHIBA_UFS_PREFIX_WRITE_TEST","SHIBA_UFS_BLOCK_WRITE_TEST",
                 "SHIBA_UFS_FILESYSTEM_TEST","SHIBA_UFS_IMAGE_RESTORE_TEST","SHIBA_UFS_ROOT_WRITE"):
        flags={**active,"SHIBA_UFS_GPT_ROLLBACK_TEST":1}
        flags[flag]=0 if flag in active else 1
        variants.append(("inactive-"+flag,flags))
    variants.append(("module-only-ufs",{**active,"SCSI_UFSHCD":0,"SCSI_UFSHCD_MODULE":1,
                                          "SHIBA_UFS_GPT_ROLLBACK_TEST":1}))
    variants=[(name,{**flags,"ROLLBACK_EXPECT_ACTIVE":int(name in ('rollback','legacy'))}) for name,flags in variants]
    return compile_controls(args.kernel.resolve(), "policy", {"under-test.h": generated}, variants, args.evidence)


if __name__ == "__main__":
    raise SystemExit(main())
