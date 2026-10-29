"""Durable backup receive path, with modeled SSH and real disposable host files."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import sys
sys.dont_write_bytecode = True
import time
from unittest.mock import patch

repo = Path(__file__).parents[1]
module_path = repo / "tools/shiba_ufs_backup.py"
assert module_path.exists(), "Missing durable host backup receiver"
spec = importlib.util.spec_from_file_location("backup", module_path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
blob = b"S" * 1048576
expected_digest = hashlib.sha256(blob * 64).hexdigest()
results = []
for case in ("success", "unapproved", "wrong-plan", "wrong-request", "wrong-script", "insufficient-time", "identity-change", "prepare-failure", "malformed-proof", "short-transfer", "transfer-failure", "digest-mismatch", "remote-changed", "file-fsync-failure", "directory-fsync-failure", "data-fsync-failure", "data-directory-fsync-failure", "metadata-fsync-failure", "late-completion", "replay"):
    with tempfile.TemporaryDirectory(prefix="shiba-backup-host-test-") as tmp:
        a = Path(tmp)
        (a / "ufs-boot-a-backup.sh").write_bytes((repo / "tools/ufs-boot-a-backup.sh").read_bytes())
        script_sha = hashlib.sha256((a / "ufs-boot-a-backup.sh").read_bytes()).hexdigest()
        request = m.expected_request(script_sha)
        if case == "wrong-request": request["bytes"] = 4096
        raw = (json.dumps(request) + "\n").encode()
        (a / "backup-request.json").write_bytes(raw)
        (a / "plan.json").write_text(json.dumps({"backup_request_sha256":hashlib.sha256(raw).hexdigest()}))
        approval = {"approved_by_owner":case != "unapproved", "plan_sha256":hashlib.sha256((a / "plan.json").read_bytes()).hexdigest()}
        if case == "wrong-plan": approval["plan_sha256"] = "0" * 64
        (a / "approval.json").write_text(json.dumps(approval))
        if case == "wrong-script": (a / "ufs-boot-a-backup.sh").write_text("exit 0\n")
        if case == "replay": (a / "boot-a-backup-attempt.json").write_text("{}")
        calls = []
        def runner(argv, timeout, stdout=None):
            calls.append((argv, timeout))
            assert 0 < timeout <= 35
            command = argv[-1]
            if len(calls) == 1:
                assert command.startswith("/bin/busybox timeout -s KILL 30 /bin/sh -c ")
                proof = f"SHIBA_UFS_BACKUP_READY partition=boot_a lun=0 start512=1227824 size512=131072 lbs=4096 bytes=67108864 sha256={expected_digest}\n".encode()
                if case == "prepare-failure": return subprocess.CompletedProcess(argv, 1, b"", b"fixture failure")
                if case == "malformed-proof": proof += b"unexpected\n"
                return subprocess.CompletedProcess(argv, 0, proof, b"dd fixture stats")
            if len(calls) == 2:
                assert command == "/bin/busybox cat /run/ufs-boot-a-backup-72/boot-a.bin"
                if case == "transfer-failure": raise subprocess.TimeoutExpired(argv, timeout)
                if case == "short-transfer": stdout.write(b"S")
                else:
                    for n in range(64): stdout.write(blob if case != "digest-mismatch" else b"X" * len(blob))
                return subprocess.CompletedProcess(argv, 0, None, b"")
            assert len(calls) == 3 and command == "/bin/busybox sha256sum /run/ufs-boot-a-backup-72/boot-a.bin"
            digest = "0" * 64 if case == "remote-changed" else expected_digest
            return subprocess.CompletedProcess(argv, 0, (digest + "  /run/ufs-boot-a-backup-72/boot-a.bin\n").encode(), b"")
        original_fsync = os.fsync
        late = [False]
        real_monotonic = time.monotonic
        def fsync(fd):
            import stat
            isdir = stat.S_ISDIR(os.fstat(fd).st_mode)
            is_metadata = (a / "boot-a.backup.json").exists()
            if case == "metadata-fsync-failure" and is_metadata: raise OSError("fixture metadata fsync failure")
            if case == "late-completion" and is_metadata: late[0] = True
            if case == "data-fsync-failure" and len(calls) == 3 and not isdir: raise OSError("fixture data fsync failure")
            if case == "data-directory-fsync-failure" and len(calls) == 3 and isdir: raise OSError("fixture data directory fsync failure")
            if case == "file-fsync-failure" and not isdir: raise OSError("fixture file fsync failure")
            if case == "directory-fsync-failure" and isdir: raise OSError("fixture directory fsync failure")
            original_fsync(fd)
        error = None
        try:
            with patch.object(m.os, "fsync", fsync), patch.object(m.time, "monotonic", lambda:real_monotonic() + (200 if late[0] else 0)):
                result = m.perform_backup(a, lambda command:["fixture-ssh", command], lambda:case != "identity-change", time.monotonic() + (1 if case == "insufficient-time" else 120), runner=runner)
        except Exception as exc: error = type(exc).__name__
        if case == "success":
            assert error is None and result["accepted"] is True, error
            assert result["sha256"] == expected_digest and len(calls) == 3
            assert (a / "boot-a.full.bin").stat().st_size == 67108864
            assert (a / "boot-a.prefix-64k.bin").read_bytes() == b"S" * 65536
            assert (a / "boot-a.full.bin").stat().st_mode & 0o777 == 0o400
            assert not (a / "boot-a.full.partial").exists()
            # Same artifacts may never launch a second target command.
            count = len(calls)
            try: m.perform_backup(a, lambda command:["fixture-ssh",command], lambda:True, time.monotonic()+120, runner=runner)
            except FileExistsError: pass
            else: raise AssertionError("repeat backup was accepted")
            assert len(calls) == count
        else:
            assert error is not None, case
            if case in ("unapproved", "wrong-plan", "wrong-request", "wrong-script", "insufficient-time", "identity-change", "file-fsync-failure", "directory-fsync-failure", "replay"):
                assert not calls, (case, calls)
            if case in ("metadata-fsync-failure", "late-completion"):
                metadata = json.loads((a / "boot-a.backup.json").read_text())
                assert "accepted" not in metadata and len(calls) == 3
                assert (a / "boot-a.full.bin").stat().st_size == 67108864
            else:
                assert not (a / "boot-a.backup.json").exists(), case
        results.append(dict(case=case, error=error, ssh_calls=len(calls)))
print(json.dumps(dict(cases=results, scope="actual host receiver and filesystem/fsync; SSH/device modeled"), indent=2))

# Exercise the real RTK/subprocess byte boundary, not the modeled SSH runner.
with tempfile.TemporaryDirectory(prefix="shiba-binary-receive-") as tmp:
    output = Path(tmp) / "stream"
    with output.open("wb") as stream:
        binary = m.run(["python3", "-c", "import sys;sys.stdout.buffer.write(bytes(range(256))*4096)"], timeout=5, stdout=stream)
    assert binary.returncode == 0 and binary.stdout is None and binary.stderr == b""
    assert output.read_bytes() == bytes(range(256)) * 4096
