#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the standalone storage simulator with anonymous sockets only."""
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile

if not __debug__:
    raise RuntimeError("The storage tests require Python assertions")


def executable(tmp):
    if path := os.environ.get("SHIBA_STORAGE_SIMULATOR"):
        return Path(path).resolve(strict=True)
    tools = Path(__file__).resolve().parents[2] / "tools"
    exe = tmp / "shiba-storage-proxy-test"
    subprocess.run([
        "cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Wformat=2", "-Werror",
        "-fsanitize=undefined", "-fno-sanitize-recover=all",
        tools / "shiba-storage-model.c", tools / "shiba-storage-proxy-test.c", "-o", exe,
    ], check=True)
    return exe


@contextmanager
def session(exe, status=0, kind=socket.SOCK_SEQPACKET, args=("--simulate",)):
    client, server = socket.socketpair(socket.AF_UNIX, kind)
    with client, server, subprocess.Popen([exe, *args], stdin=server,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        server.close()
        try:
            yield client
            client.close()
            out, err = proc.communicate(timeout=6)
            assert proc.returncode == status and not out and not err, (proc.returncode, out, err)
        finally:
            if proc.poll() is None:
                proc.kill()


FAULTS = {"io-first": 1, "io-after-miss": 2, "io-after-hit": 3}


def startup(exe, model, scenario):
    command = [model, "--simulate", scenario]
    with session(exe) as client:
        if scenario == "three":
            return subprocess.check_output(command, stdin=client, timeout=6)
        # Relay real packets until the selected probe. Exercise EOF, a short
        # reply and an oversized reply without changing the simulator itself.
        probe = FAULTS[scenario]
        front, back = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with front, back, subprocess.Popen(command, stdin=front, stdout=subprocess.PIPE) as proc:
            front.close()
            try:
                client.settimeout(5)
                back.settimeout(5)
                for i in range(1, probe + 1):
                    raw = back.recv(4096)
                    assert len(raw) == 552 and client.send(raw) == len(raw)
                    reply = client.recv(4096)
                    assert len(reply) == 536
                    if i == probe:
                        if probe == 1:
                            break
                        reply = reply[:-1] if probe == 2 else reply + b"x"
                    assert back.send(reply) == len(reply)
                back.close()
                out, _ = proc.communicate(timeout=6)
                assert proc.returncode == 0
                return out
            finally:
                if proc.poll() is None:
                    proc.kill()


def check_startup(exe, model, early):
    assert startup(exe, model, "three") == (b"unavailable\n" if early else b"TP\n")
    for scenario in FAULTS:
        assert startup(exe, model, scenario) == b"unavailable\n"
    print(f"Trusty storage simulator early TDP={early} passed startup and three transport faults")


def packet(cmd, body=b"", result=0):
    return struct.pack("<6I", cmd, 0x87654321, 0, 24 + len(body), result, 0) + body


def request(op=4, address=0, count=1):
    frame = bytearray(512)
    frame[484:500] = bytes(range(16))
    struct.pack_into(">HHHH", frame, 504, address, count, 0, op)
    return packet(16, struct.pack("<4I", 0, 512, 512 * (count or 1), 0) + frame)


def tag(kind, address):
    return struct.pack(">BH", kind, address) + bytes(509)


def check(exe):
    result = subprocess.run([exe, "--simulate"], input=b"", capture_output=True, timeout=5)
    assert result.returncode == 2 and not result.stdout and not result.stderr
    for args in ([], ["--simulate", "extra"], ["--unknown"]):
        with session(exe, 2, args=args):
            pass
    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        with session(exe, 2, kind):
            pass

    def exchange(raw, expected):
        assert client.send(raw) == len(raw)
        assert client.recv(4096) == expected

    with session(exe) as client:
        client.settimeout(5)
        for name in (b"0", b"alternate/0", b"persist/0", b"persist/nsp", b"0\0", b"../0"):
            result = 5 if name in (b"0", b"alternate/0", b"persist/0") else 4
            exchange(packet(4, struct.pack("<I", 1) + name), packet(5, result=result))
        exchange(request(2, 0, 0), packet(17, tag(1, 0)))
        exchange(request(address=32766, count=2), packet(17, tag(2, 32766) + tag(2, 32767)))
        exchange(request(address=32768), packet(17, tag(3, 32768)))
        for bad in (request()[:-1], request() + b"x", request(address=32767, count=2),
                    request(address=65535, count=2), request(2, 1, 0)):
            exchange(bad, packet(17, result=2))
        for op in (1, 3, 5, 0xffff):
            exchange(request(op), packet(17, result=4))
        exchange(request(), packet(17, tag(2, 0)))

    for raw in (b"", bytes(23), request() + bytes(1025)):
        with session(exe, 1) as client:
            client.settimeout(5)
            client.send(raw)
            assert not client.recv(4096)
    with session(exe, 1) as client:
        client.settimeout(5)
        rights = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", client.fileno()))]
        client.sendmsg([request()], rights)
        assert not client.recv(4096)
    with session(exe, 1) as client:
        client.settimeout(5)
        assert not client.recv(4096)
    with session(exe) as client:
        client.settimeout(5)
        for _ in range(64):
            exchange(request(), packet(17, tag(2, 0)))
        assert not client.recv(4096)
    print("Trusty storage simulator passed packet, refusal, timeout and session limit checks")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with tempfile.TemporaryDirectory() as directory:
            check(executable(Path(directory)))
    elif len(sys.argv) == 4 and sys.argv[1] == "--startup":
        root = Path(__file__).resolve().parent
        assert sys.argv[2] in ("deferred", "early")
        sys.stdout.buffer.write(startup(root / "shiba-storage-proxy-test", root / sys.argv[2], sys.argv[3]))
    else:
        sys.exit(2)
