"""Focused compiler/actual-C RAM model runner; no target or real metadata input."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import subprocess
import tempfile


SOURCE_FILES = (
    "tools/shiba-ufs-gpt-core.h",
    "tools/shiba-ufs-gpt-repair-core.h",
    "tools/shiba_gpt_fixtures.py",
    "tests/ufs-gpt-repair.c",
    "tests/ufs-gpt-repair.py",
    "tests/gpt-repair-fixtures.py",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openssl-dev", type=Path, required=True)
    parser.add_argument("--openssl-lib", type=Path, required=True)
    parser.add_argument("--evidence", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--old-only", action="store_true")
    modes.add_argument("--mutation-skip-archive-semantics", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    spec = importlib.util.spec_from_file_location(
        "repair_public_fixtures", root / "tests/gpt-repair-fixtures.py"
    )
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    record = {
        "kind": "original-gpt-repair-host-model-v1",
        "old_only": args.old_only,
        "source_files": {},
        "normalization": (
            "Only recorded source-root and temporary-directory prefixes become "
            "<source> and <temporary>; executed argv is unchanged."
        ),
    }
    for name in SOURCE_FILES:
        path = root / name
        if path.exists():
            record["source_files"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="shiba-gpt-repair-") as temporary:
        folder = Path(temporary)
        record["fixture"] = fixture.write_header(folder / "repair-fixtures.h")
        output = folder / "repair-model"
        test_source = root / "tests/ufs-gpt-repair.c"
        if args.mutation_skip_archive_semantics:
            # Mutate only a temporary copy; the maintained header is untouched.
            copied = folder / "source"
            (copied / "tools").mkdir(parents=True)
            (copied / "tests").mkdir()
            test_source = copied / "tests/ufs-gpt-repair.c"
            test_source.write_bytes((root / "tests/ufs-gpt-repair.c").read_bytes())
            (copied / "tools/shiba-ufs-gpt-core.h").write_bytes(
                (root / "tools/shiba-ufs-gpt-core.h").read_bytes()
            )
            name = "tools/shiba-ufs-gpt-repair-core.h"
            original = (root / name).read_text()
            before = "if (!gpt_repair_archive_valid(p, b)) goto out;"
            after = "if (0 && !gpt_repair_archive_valid(p, b)) goto out;"
            if original.count(before) != 1:
                raise ValueError("Semantic-gate mutation source does not match")
            mutated = original.replace(before, after)
            (copied / name).write_text(mutated)
            record["mutation"] = {
                "kind": "temporary semantic-gate bypass",
                "source": name,
                "original_sha256": hashlib.sha256(original.encode()).hexdigest(),
                "mutated_sha256": hashlib.sha256(mutated.encode()).hexdigest(),
            }

        def normalize(value):
            return value.replace(str(folder), "<temporary>").replace(str(root), "<source>")

        command = [
            os.environ.get("CC", "cc"),
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-O1",
            "-g",
            "-fsanitize=undefined",
            "-fno-sanitize-recover=undefined",
            "-I" + str(args.openssl_dev / "include"),
            "-I" + str(folder),
            str(test_source),
            "-L" + str(args.openssl_lib / "lib"),
            "-Wl,-rpath," + str(args.openssl_lib / "lib"),
            "-lcrypto",
            "-o",
            str(output),
        ]
        if args.old_only:
            command.insert(1, "-DGPT_REPAIR_OLD_ONLY=1")
        compiled = subprocess.run(command, capture_output=True, text=True, timeout=60)
        record["compile"] = {
            "argv": [normalize(argument) for argument in command],
            "returncode": compiled.returncode,
            "stdout": normalize(compiled.stdout),
            "stderr": normalize(compiled.stderr),
        }
        if compiled.returncode == 0:
            result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
            record["model"] = {
                "returncode": result.returncode,
                "stdout": normalize(result.stdout),
                "stderr": normalize(result.stderr),
            }
        record["passed"] = (
            compiled.returncode == 0 and record.get("model", {}).get("returncode") == 0
        )
    if args.evidence:
        with args.evidence.open("x") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
    print(json.dumps(record, sort_keys=True))
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
