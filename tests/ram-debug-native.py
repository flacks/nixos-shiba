"""Run packed ARM userspace natively in disposable root/network/PID namespaces.

Root only, on aarch64, under unshare -m -n -p -f --mount-proc. This qualifies
userspace and authentication, not the phone kernel, USB or watchdog.
"""
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import socket
import stat
import subprocess
import sys
import tempfile
import time

assert os.geteuid() == 0 and platform.machine() == "aarch64"
assert os.readlink("/proc/self/ns/net") != sys.argv[2], "Network must be isolated"
packed = Path(sys.argv[1]).read_bytes()
archive = gzip.decompress(packed)

def run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, timeout=10, **kw)

with tempfile.TemporaryDirectory(prefix="shiba-debug-native-", dir="/dev/shm") as tmp:
    tmp = Path(tmp)
    root = tmp / "root"
    root.mkdir(mode=0o700)
    # Independent newc reader: consume the actual packed initramfs, not a
    # separately assembled root. Symlinks are created after all regular paths.
    offset = 0
    links = []
    while True:
        assert archive[offset:offset + 6] == b"070701"
        fields = [int(archive[offset + 6 + n * 8:offset + 14 + n * 8], 16) for n in range(13)]
        mode, size, major, minor, namesize = fields[1], fields[6], fields[9], fields[10], fields[11]
        name = archive[offset + 110:offset + 110 + namesize - 1].decode()
        offset = (offset + 110 + namesize + 3) & ~3
        payload = archive[offset:offset + size]
        assert len(payload) == size
        offset = (offset + size + 3) & ~3
        if name == "TRAILER!!!":
            break
        assert not name.startswith("/") and ".." not in Path(name).parts
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if stat.S_ISDIR(mode):
            target.mkdir(exist_ok=True)
        elif stat.S_ISREG(mode):
            target.write_bytes(payload)
        elif stat.S_ISLNK(mode):
            links.append((target, payload.decode()))
            continue
        elif stat.S_ISCHR(mode):
            os.mknod(target, mode, os.makedev(major, minor))
        else:
            raise AssertionError((name, mode))
        os.chmod(target, stat.S_IMODE(mode))
    for target, destination in links:
        target.symlink_to(destination)

    applets = run([str(root / "bin/busybox"), "--list"])
    assert applets.returncode == 0, applets.stderr
    required = {"sh", "mount", "uname", "sleep", "cat", "mkdir", "ln", "ip", "ping", "httpd", "timeout", "cp", "chmod"}
    assert required <= set(applets.stdout.splitlines())
    started = time.monotonic()
    timeout_result = run([str(root / "bin/busybox"), "timeout", "-s", "KILL", "1",
                          str(root / "bin/busybox"), "sleep", "4"])
    assert timeout_result.returncode in (-9, 137) and time.monotonic() - started < 3.5, (
        timeout_result.returncode, timeout_result.stderr)
    for name in ("init", "lib/ram-debug-runtime.sh", "libexec/ram-debug-sshd.sh"):
        syntax = run([str(root / "bin/busybox"), "sh", "-n", str(root / name)])
        assert syntax.returncode == 0, syntax.stderr
    # Prevent the test's diagnostic markers from reaching the builder's kmsg.
    (root / "dev/kmsg").unlink()
    (root / "dev/kmsg").touch(mode=0o600)
    # Target init mounts devtmpfs. Supply its controlling-tty node in this
    # isolated harness without exposing the builder's /dev to the chroot.
    os.mknod(root / "dev/tty", stat.S_IFCHR | 0o666, os.makedev(5, 0))
    subprocess.run(["mount", "--make-rprivate", "/"], check=True)
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    subprocess.run(["ip", "addr", "add", "172.16.88.2/32", "dev", "lo"], check=True)
    subprocess.run(["mount", "-t", "proc", "proc", str(root / "proc")], check=True)
    subprocess.run(["mount", "-t", "devpts", "-o", "newinstance,ptmxmode=666,mode=620", "devpts", str(root / "dev/pts")], check=True)
    server = None
    checks = ["packed timeout -s KILL terminates sleeping command"]
    def check(value, name):
        assert value, name
        checks.append(name)
    try:
        for name in ("owner", "stranger"):
            result = run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp / name)])
            assert result.returncode == 0, result.stderr
        packed_authorization = hashlib.sha256((root / "etc/shiba/authorized_keys").read_bytes()).hexdigest()
        (root / "etc/shiba/authorized_keys").write_bytes((tmp / "owner.pub").read_bytes())
        server_args = ["chroot", str(root), "/bin/sh", "/libexec/ram-debug-sshd.sh"]
        with (tmp / "server.log").open("w") as log:
            server = subprocess.Popen(server_args, stdout=log, stderr=log)
        for _ in range(100):
            if server.poll() is not None:
                raise AssertionError((tmp / "server.log").read_text())
            with socket.socket() as connection:
                if connection.connect_ex(("172.16.88.2", 22)) == 0:
                    break
            time.sleep(.05)
        else:
            raise AssertionError("SSH did not listen")
        public = next(line for line in (root / "run/ssh/host-public-key").read_text().splitlines() if line.startswith("ssh-ed25519 "))
        (tmp / "known_hosts").write_text("172.16.88.2 " + " ".join(public.split()[:2]) + "\n")
        def ssh(command=None, key="owner", options=(), keep_input=False):
            args = ["ssh", "-F", "/dev/null", "-o", "ConnectTimeout=3", "-o", "BatchMode=yes",
                    "-o", "IdentityAgent=none", "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
                    "-o", f"UserKnownHostsFile={tmp / 'known_hosts'}", "-i", str(tmp / key), *options, "root@172.16.88.2"]
            args += [] if command is None else [command]
            if not keep_input:
                return run(args)
            # Model a live interactive terminal. An inherited EOF causes the
            # client to close the PTY before the remote shell starts; tracing
            # showed master close -> SIGHUP, independently of authentication.
            reader, writer = os.pipe()
            try:
                return run(args, stdin=reader)
            finally:
                os.close(reader)
                os.close(writer)
        for _ in range(3):
            result = ssh("printf SHIBA_NATIVE_SSH_OK")
            check(result.returncode == 0 and result.stdout == "SHIBA_NATIVE_SSH_OK", "authenticated command")
        result = ssh("true", key="stranger")
        check(result.returncode == 255 and "Permission denied" in result.stderr, "wrong key rejected")
        result = ssh("true", options=("-vv", "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=none,password,keyboard-interactive"))
        check(result.returncode == 255 and "Authentications that can continue: publickey" in result.stderr, "password and none unavailable")
        result = ssh(options=("-W", "127.0.0.1:22"))
        check(result.returncode == 255, "forwarding rejected")
        result = ssh("test -t 0 && printf SHIBA_NATIVE_PTY_OK", options=("-tt",), keep_input=True)
        assert result.returncode == 0 and "SHIBA_NATIVE_PTY_OK" in result.stdout, (
            result.returncode, result.stdout, result.stderr, (tmp / "server.log").read_text())
        checks.append("PTY login with live input")
        for name in ("root/.ssh/authorized_keys", "run/ssh/hostkey"):
            check(stat.S_IMODE((root / name).stat().st_mode) == 0o600, name + " mode")
        server.terminate()
        server.wait(timeout=3)
        server = None
        (root / "etc/shiba/authorized_keys").write_bytes(b"")
        result = run(["chroot", str(root), "/bin/sh", "/libexec/ram-debug-sshd.sh"])
        check(result.returncode != 0, "empty authorization fails closed")
        with socket.socket() as connection:
            check(connection.connect_ex(("172.16.88.2", 22)) != 0, "no listener after authorization failure")
        print(json.dumps({"system": "aarch64-linux", "actual_native_execution": True,
                          "archive_sha256": hashlib.sha256(archive).hexdigest(),
                          "initramfs_sha256": hashlib.sha256(packed).hexdigest(),
                          "packed_authorization_sha256": packed_authorization, "checks": checks,
                          "required_applets": sorted(required), "phone_or_kernel_proven": False}))
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=3)
        subprocess.run(["umount", str(root / "dev/pts")], check=True)
        subprocess.run(["umount", str(root / "proc")], check=True)
