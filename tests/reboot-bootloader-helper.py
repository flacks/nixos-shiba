"""Compile the actual fixed reboot helper through harmless syscall adapters."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--normal-reset-mutation", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    helper = root / "tools/shiba-reboot-bootloader.c"
    record = {
        "kind": "shiba-bootloader-reboot-host-C-v1",
        "feature_source_present": helper.is_file(),
        "source_files": {},
        "normalization": "Recorded source/temp prefixes only are normalized; execution uses the real argv.",
        "limits": "Actual C when present; explicit refusing absence adapter otherwise. No real sync/reboot/device access.",
    }
    for name in ("tools/shiba-reboot-bootloader.c", "tests/reboot-bootloader-helper.c",
                 "tests/reboot-bootloader-helper.py"):
        path = root / name
        if path.is_file():
            record["source_files"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="shiba-bootloader-reboot-") as temporary:
        folder = Path(temporary)
        output = folder / "reboot-model"
        test_source = root / "tests/reboot-bootloader-helper.c"
        if args.normal_reset_mutation:
            (folder / "tests").mkdir()
            (folder / "tools").mkdir()
            copied = folder / "tests/reboot-bootloader-helper.c"
            copied.write_bytes(test_source.read_bytes())
            test_source = copied
            original = helper.read_text()
            if original.count("LINUX_REBOOT_CMD_RESTART2") != 1:
                raise ValueError("Mutation no longer matches the fixed syscall source")
            mutated = original.replace("LINUX_REBOOT_CMD_RESTART2", "LINUX_REBOOT_CMD_RESTART")
            (folder / "tools/shiba-reboot-bootloader.c").write_text(mutated)
            record["mutation"] = {
                "kind": "temporary RESTART2-to-RESTART substitution",
                "mutated_sha256": hashlib.sha256(mutated.encode()).hexdigest(),
            }

        def normalize(text):
            return text.replace(temporary, "<temporary>").replace(str(root), "<source>")

        command = [
            os.environ.get("CC", "cc"), "-std=c11", "-O2", "-g",
            "-Wall", "-Wextra", "-Wformat=2", "-Werror",
            "-D_FORTIFY_SOURCE=3", "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
            str(test_source), "-o", str(output),
        ]
        compiled = subprocess.run(command, capture_output=True, text=True, timeout=30)
        record["compile"] = {
            "argv": [normalize(value) for value in command], "returncode": compiled.returncode,
            "stdout": normalize(compiled.stdout), "stderr": normalize(compiled.stderr),
        }
        if compiled.returncode == 0:
            result = subprocess.run([str(output)], capture_output=True, text=True, timeout=10)
            record["model"] = {
                "returncode": result.returncode,
                "stdout": normalize(result.stdout), "stderr": normalize(result.stderr),
            }
        record["passed"] = compiled.returncode == 0 and record.get("model", {}).get("returncode") == 0
    if args.evidence:
        with args.evidence.open("x") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
    print(json.dumps(record, sort_keys=True))
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
