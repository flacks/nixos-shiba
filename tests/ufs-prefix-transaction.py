"""Compile and execute the actual C transaction; never open a target device."""
from pathlib import Path
import json
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
assert (root / "tools/shiba-ufs-prefix.c").exists(), "Missing serialized SG_IO transaction"
with tempfile.TemporaryDirectory(prefix="shiba-prefix-transaction-") as tmp:
    output = Path(tmp) / "test"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-g", str(root / "tests/ufs-prefix-transaction.c"),
                    "-o", str(output)], check=True)
    subprocess.run([str(output)], check=True)
    production = Path(tmp) / "producer"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                    str(root / "tools/shiba-ufs-prefix.c"), "-o", str(production)], check=True)
    # Host lacks the immutable Shiba initrd/cohort; production mode must reject
    # before opening a block device. This is not a hardware SG_IO test.
    rejected = subprocess.run([str(production)], capture_output=True, text=True)
    assert rejected.returncode == 1 and '"phase":"preflight"' in rejected.stdout, rejected
    blocked = Path(tmp) / "blocked-output"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                    str(root / "tests/ufs-prefix-output.c"), "-o", str(blocked)], check=True)
    subprocess.run([str(blocked)], check=True)
print(json.dumps(dict(actual_C_transaction=True, transport="disposable RAM model", hardware=False)))
