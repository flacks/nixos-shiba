"""Run the unchanged repair core through actual kernel admission C on public RAM spans."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
FIXTURE_SHA256 = "6d76f3b59d6dfbca5c1f75340c5dd1f306e9b645926a8a87be624bf2841716a8"
FLAGS = (
    "SHIBA_UFS_GPT_REPAIR_TEST", "SHIBA_UFS_GPT_TEST", "SHIBA_UFS_READ_ONLY",
    "SHIBA_UFS_HANDOFF", "SCSI_UFSHCD", "SHIBA_UFS_PREFIX_WRITE_TEST",
    "SHIBA_UFS_BLOCK_WRITE_TEST", "SHIBA_UFS_FILESYSTEM_TEST",
    "SHIBA_UFS_IMAGE_RESTORE_TEST", "SHIBA_UFS_ROOT_WRITE",
)
SOURCE_FILES = (
    "tests/ufs-gpt-repair-kernel-transaction.c", "tests/ufs-gpt-repair-kernel-transaction.py",
    "tools/shiba-ufs-gpt-core.h", "tools/shiba-ufs-gpt-repair-core.h",
    "tests/gpt-repair-fixtures.py", "tools/shiba_gpt_fixtures.py",
)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def extract(raw, start, end):
    """Retain whole marked bodies byte for byte, without rewriting parser/policy C."""
    if raw.count(start) != 1 or raw.count(end) != 1:
        raise ValueError("Actual kernel source boundary is absent or not unique: " + start.decode())
    first = raw.index(start)
    last = raw.index(end, first) + len(end)
    return raw[first:last]


def public_pair(root, output):
    source = root / "tests/gpt-repair-fixtures.py"
    if sha256(source.read_bytes()) != FIXTURE_SHA256:
        raise ValueError("Public repair fixture source pin differs")
    spec = importlib.util.spec_from_file_location("public_repair_pair", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    primary, backup = module.base_pair()
    if len(primary) != 24576 or len(backup) != 20480:
        raise ValueError("Unexpected public edge span bounds")
    arrays = []
    for name, raw in (("base_primary", primary), ("base_backup", backup),
                      ("primary_sha256", hashlib.sha256(primary).digest()),
                      ("backup_sha256", hashlib.sha256(backup).digest())):
        lines = ["static const unsigned char " + name + "[] = {"]
        lines.extend(",".join(str(value) for value in raw[at:at + 24]) + ","
                     for at in range(0, len(raw), 24))
        arrays.append("\n".join(lines + ["};"]))
    output.write_text("/* Public synthetic base_pair only. No real input. */\n" + "\n".join(arrays) + "\n")
    return {"source_sha256": FIXTURE_SHA256, "edge_bytes": len(primary) + len(backup),
            "primary_sha256": sha256(primary), "backup_sha256": sha256(backup)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--openssl-dev", type=Path, required=True)
    parser.add_argument("--openssl-lib", type=Path, required=True)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--legacy-red", action="store_true",
                        help="Expect desired primary repair against the actual incompatible old GPT policy")
    parser.add_argument("--mutation-ignore-policy-denial", action="store_true",
                        help="Regression control: discard actual denial in the modeled RAM bridge")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    kernel = args.kernel.resolve()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if args.evidence and args.evidence.exists():
        raise FileExistsError("Evidence output already exists")
    header = (kernel / "include/linux/soc/samsung/shiba-ufs.h").read_bytes()
    transport = (kernel / "drivers/ufs/core/ufshcd.c").read_bytes()
    role = b"original" if args.legacy_red else b"repair"
    policy_body = extract(header, b"/* Bounded " + role + b" GPT experiment. */",
                          b"/* End " + role + b" GPT experiment. */")
    label = b"Original" if args.legacy_red else b"Repair"
    transport_body = extract(transport, b"/* " + label + b" GPT transport state. */",
                             b"/* End " + role + b" GPT transport state. */")
    record = {
        "kind": "shiba-gpt-repair-kernel-transaction-host-C-v1",
        "legacy_red": args.legacy_red,
        "mutation_ignore_policy_denial": args.mutation_ignore_policy_denial,
        "source_files": {name: sha256((root / name).read_bytes()) for name in SOURCE_FILES},
        "kernel_files": {"include/linux/soc/samsung/shiba-ufs.h": sha256(header),
                         "drivers/ufs/core/ufshcd.c": sha256(transport)},
        "unmodified_regions": {"policy_sha256": sha256(policy_body),
                               "transport_sha256": sha256(transport_body)},
        "normalization": "Recorded kernel/source/temp prefixes become <kernel>/<source>/<temporary>; executed argv is unchanged.",
        "limits": "Actual C core, predicate and UFS transport; modeled locks, kernel objects, RAM reads/writes and synchronous retirement. Sysfs authorization and full queue dispatch are separate suites. No device or live-kernel execution.",
    }
    with tempfile.TemporaryDirectory(prefix="shiba-gpt-repair-kernel-") as temporary:
        folder = Path(temporary)
        record["fixture"] = public_pair(root, folder / "repair-pair.h")
        (folder / "kernel-policy-under-test.h").write_bytes(policy_body + b"\n" + transport_body + b"\n")
        active = {"SHIBA_UFS_GPT_TEST"} if args.legacy_red else {
            "SHIBA_UFS_GPT_REPAIR_TEST", "SHIBA_UFS_READ_ONLY", "SHIBA_UFS_HANDOFF", "SCSI_UFSHCD"}
        output = folder / "repair-kernel-model"
        command = [os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-g",
                   "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                   "-DTEST_LEGACY=" + str(int(args.legacy_red)),
                   "-DTEST_IGNORE_DENIAL=" + str(int(args.mutation_ignore_policy_denial))]
        command += ["-DCONFIG_" + flag + "=" + str(int(flag in active)) for flag in FLAGS]
        command += ["-I" + str(args.openssl_dev / "include"), "-I" + str(folder),
                    str(root / "tests/ufs-gpt-repair-kernel-transaction.c"),
                    "-L" + str(args.openssl_lib / "lib"), "-Wl,-rpath," + str(args.openssl_lib / "lib"),
                    "-lcrypto", "-o", str(output)]

        def normalize(value):
            return value.replace(str(folder), "<temporary>").replace(str(kernel), "<kernel>").replace(str(root), "<source>")

        def result_record(result):
            return {"returncode": result.returncode, "stdout": normalize(result.stdout),
                    "stderr": normalize(result.stderr)}

        compiled = subprocess.run(command, capture_output=True, text=True, timeout=30)
        record["compile"] = {"argv": [normalize(value) for value in command], **result_record(compiled)}
        if compiled.returncode == 0:
            result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
            record["model"] = result_record(result)
        record["passed"] = (compiled.returncode == 0 and not compiled.stderr and
                            record.get("model", {}).get("returncode") == 0 and
                            not record["model"]["stderr"])
    if args.evidence:
        with args.evidence.open("x") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
    print(json.dumps(record, sort_keys=True))
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
