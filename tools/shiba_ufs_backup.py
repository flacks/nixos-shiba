"""Read-only, single-use boot_a backup for the qualified stage71 RAM image."""
from pathlib import Path
import datetime
import hashlib
import json
import os
import re
import shlex
import signal
import subprocess
import time

SIZE = 67108864
RAM_FILE = "/run/ufs-boot-a-backup-72/boot-a.bin"


def expected_request(script_sha256):
    return dict(partition="boot_a", lun=0, start512=1227824, size512=131072,
                logical_block_bytes=4096, physical_block_bytes=4096, bytes=SIZE,
                direct_full_reads=2, ufs_data_writes=0, automatic_retries=0,
                host_window_seconds=120, prepare_timeout_seconds=30,
                transfer_timeout_seconds=35, minimum_remaining_seconds=80,
                script_sha256=script_sha256)


def sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(Path(path).parent)


def run(argv, timeout, stdout=None, *, stdin=None, text=False, pass_fds=()):
    # RTK can leave its SSH child alive if only the proxy PID is killed.
    # Own a separate process group and retire/drain it before reporting failure.
    process = subprocess.Popen(["rtk", "proxy", *argv], start_new_session=True,
                               stdin=subprocess.DEVNULL if stdin is None else stdin,
                               stdout=subprocess.PIPE if stdout is None else stdout,
                               stderr=subprocess.PIPE, text=text, pass_fds=pass_fds)
    try:
        output, error = process.communicate(timeout=timeout)
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise
    return subprocess.CompletedProcess(argv, process.returncode, output, error)


def perform_backup(artifacts, make_ssh, still_same, deadline, runner=run):
    a = Path(artifacts)
    approval = json.loads((a / "approval.json").read_text())
    plan_sha = sha_file(a / "plan.json")
    if not approval["approved_by_owner"] or approval["plan_sha256"] != plan_sha:
        raise RuntimeError("Backup approval does not bind this plan")
    plan = json.loads((a / "plan.json").read_text())
    if sha_file(a / "backup-request.json") != plan["backup_request_sha256"]:
        raise RuntimeError("Backup request changed")
    request = json.loads((a / "backup-request.json").read_text())
    script = a / "ufs-boot-a-backup.sh"
    if request != expected_request(sha_file(script)):
        raise RuntimeError("Unexpected backup scope or script")
    if deadline - time.monotonic() < request["minimum_remaining_seconds"]:
        raise RuntimeError("Insufficient bounded backup window")
    if not still_same():
        raise RuntimeError("Backup USB identity changed")
    # Durable one-use reservation precedes every target command. On failure
    # preserve partial files; no automatic preparation or transfer retry.
    save(a / "boot-a-backup-attempt.json", dict(
        utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        plan_sha256=plan_sha, request_sha256=plan["backup_request_sha256"]))

    def command(text, timeout, stdout=None):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not still_same():
            raise RuntimeError("Backup deadline or USB identity gate failed")
        response = runner(make_ssh(text), timeout=min(timeout, remaining), stdout=stdout)
        if time.monotonic() >= deadline or not still_same():
            raise RuntimeError("Backup deadline or USB identity changed during command")
        if response.returncode != 0:
            raise RuntimeError("Read-only backup SSH command failed")
        return response

    preparation = command("/bin/busybox timeout -s KILL 30 /bin/sh -c " +
                          shlex.quote(script.read_text()), 32)
    pattern = (rb"SHIBA_UFS_BACKUP_READY partition=boot_a lun=0 start512=1227824 "
               rb"size512=131072 lbs=4096 bytes=67108864 sha256=([0-9a-f]{64})\n")
    match = re.fullmatch(pattern, preparation.stdout)
    if not match:
        raise RuntimeError("Malformed or incomplete direct-read backup proof")
    expected_sha = match[1].decode("ascii")
    partial = a / "boot-a.full.partial"
    fd = os.open(partial, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w+b") as stream:
        command("/bin/busybox cat " + RAM_FILE, 35, stdout=stream)
        stream.flush()
        if os.fstat(stream.fileno()).st_size != SIZE:
            raise RuntimeError("Short or oversized backup transfer")
        if sha_file(partial) != expected_sha:
            raise RuntimeError("Host backup digest differs from both direct reads")
        confirmation = command("/bin/busybox sha256sum " + RAM_FILE, 5)
        if confirmation.stdout != (expected_sha + "  " + RAM_FILE + "\n").encode():
            raise RuntimeError("RAM source changed during backup transfer")
        os.fchmod(stream.fileno(), 0o400)
        os.fsync(stream.fileno())
    full = a / "boot-a.full.bin"
    os.link(partial, full, follow_symlinks=False)
    partial.unlink()
    prefix = a / "boot-a.prefix-64k.bin"
    with full.open("rb") as original:
        head = original.read(65536)
    if len(head) != 65536:
        raise RuntimeError("Original prefix unavailable")
    fd = os.open(prefix, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(head)
        stream.flush()
        os.fchmod(stream.fileno(), 0o400)
        os.fsync(stream.fileno())
    sync_directory(a)
    # Reopen the durable off-device copies independently of the receive FD.
    if full.stat().st_size != SIZE or sha_file(full) != expected_sha:
        raise RuntimeError("Independent durable backup readback failed")
    prefix_sha = hashlib.sha256(head).hexdigest()
    if prefix.stat().st_size != 65536 or sha_file(prefix) != prefix_sha:
        raise RuntimeError("Independent restore-prefix readback failed")
    metadata = dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    plan_sha256=plan_sha, request=request, bytes=SIZE,
                    sha256=expected_sha, prefix_bytes=65536, prefix_sha256=prefix_sha,
                    full_file=full.name, prefix_file=prefix.name,
                    direct_full_reads=2, ssh_commands=3, ufs_data_writes=0,
                    host_file_and_directory_fsync=True, independent_host_readback=True,
                    limits="Read agreement and host durability; no target write or power-loss qualification")
    save(a / "boot-a.backup.json", metadata)
    if time.monotonic() >= deadline:
        raise RuntimeError("Backup completed outside the host window")
    return dict(accepted=True, **metadata)
