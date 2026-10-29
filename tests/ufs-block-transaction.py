"""Actual O_DIRECT file operations; only the device's SG_IO completion is modeled."""
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
assert (root / "tools/shiba-ufs-block.c").exists(), "Missing synchronous normal-block producer"
with tempfile.TemporaryDirectory(prefix="shiba-block-test-") as tmp:
    output = Path(tmp) / "transaction"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1",
                    "-fsanitize=undefined", str(root / "tests/ufs-block-transaction.c"),
                    "-o", str(output)], check=True)
    cases = []
    scenarios = ("success", "short-original", "wrong-original", "wrong-pattern", "wrong-restore",
                 "error-after-write", "eintr-after-write", "short-pattern", "short-restore",
                 "data-sync-error", "restore-sync-error", "flush-error", "flush-status",
                 "flush-residual", "flush-sense", "pre-abort", "interrupt-at-begin",
                 "interrupt-after-write", "buffered")
    for case in scenarios:
        result = subprocess.run([str(output), case], capture_output=True, text=True, timeout=20)
        assert result.returncode == 0, (case, result.stdout, result.stderr)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        summary, records = rows[-1], rows[:-1]
        assert summary["actual_direct_io"] and summary["accepted"] == (case == "success")
        assert summary["restored"] == (case != "short-restore")
        assert len(records) == summary["syscalls"] <= 9
        if case == "success":
            assert [r["operation"] for r in records] == ["pread", "pwrite", "fdatasync", "SG_IO",
                "pread", "pwrite", "fdatasync", "SG_IO", "pread"]
            assert all(r["accepted"] is True for r in records)
        assert all("cdb" not in r for r in records if r["operation"] != "SG_IO")
        cases.append(summary)
    blocked = subprocess.run([str(output), "blocked-output"], capture_output=True, text=True, timeout=10)
    assert blocked.returncode == 0, (blocked.stdout, blocked.stderr)
    proof = json.loads(blocked.stdout)
    assert proof["restored_before_diagnostics"] and proof["actual_direct_io"]
    print(json.dumps({"cases": cases, "actual_O_DIRECT_file_io": True,
                      "blocked_output": proof,
                      "sentinels_unchanged": True, "SG_IO_device_completion_modeled": True,
                      "scope": "disposable sparse regular files; partial restore deliberately remains failed"}))
