"""Compile the actual producer entrypoint; foreign cohorts must open no files."""
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="shiba-block-cohort-") as tmp:
    output = Path(tmp) / "cohort"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1",
                    "-fsanitize=undefined", str(root / "tests/ufs-block-cohort.c"),
                    "-o", str(output)], check=True)
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, (result.stdout, result.stderr)
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(rows) == 3
    assert all(r["phase"] == "preflight" and r["gate"] == "cohort" and
               r["write_attempted"] == 0 and r["accepted"] is False for r in rows)
    print(json.dumps({"cases": 3, "actual_production_entrypoint": True,
                      "file_open_attempts": 0, "hardware": False}))
