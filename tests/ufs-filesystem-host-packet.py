"""Actual sealed-FD/regular-RAM-file and child-stdin boundary; no network/device."""
from pathlib import Path
import errno
import fcntl
import hashlib
import json
import os
import stat
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import shiba_ufs_filesystem_host as host
from shiba_ufs_backup import run as process_run

assert hasattr(host, 'restore_packet'), 'Missing sealed restore packet helper'
size = 67108864
chunk = bytes(range(256)) * 256
digest = hashlib.sha256()
for _ in range(1024):
    digest.update(chunk)
expected = digest.hexdigest()  # Public fixture adapter, never the real backup.
checks = []


def refused(label, path, **kwargs):
    before = set(os.listdir('/proc/self/fd'))
    try:
        with host.restore_packet(path, **kwargs):
            raise AssertionError('Accepted bad original asset: ' + label)
    except (ValueError, OSError):
        pass
    assert set(os.listdir('/proc/self/fd')) == before, 'Leaked FD on ' + label
    checks.append(label)


with tempfile.TemporaryDirectory(prefix='shiba-host-packet-', dir='/dev/shm') as temporary:
    fixture_home = Path(temporary)
    original = fixture_home / 'public-original'
    with original.open('xb') as stream:
        for _ in range(1024):
            stream.write(chunk)
    original.chmod(0o400)
    before = set(os.listdir('/proc/self/fd'))
    for checkpoint in ('a' * 64, None, 'BAD-OPTIONAL-EVIDENCE'):
        with host.restore_packet(original, checkpoint, expected_sha256=expected) as fd:
            record = os.fstat(fd)
            assert stat.S_ISREG(record.st_mode) and record.st_size == size + 65
            assert os.read(fd, 65) == host.restore_header(checkpoint)
            observed = hashlib.sha256()
            count = 0
            while data := os.read(fd, 65536):
                count += len(data)
                observed.update(data)
            assert count == size and observed.hexdigest() == expected
            assert os.read(fd, 1) == b''
            seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
            assert fcntl.fcntl(fd, fcntl.F_GET_SEALS) & seals == seals
            for operation in (lambda: os.write(fd, b'x'), lambda: os.ftruncate(fd, size),
                              lambda: os.ftruncate(fd, size + 66)):
                try:
                    operation()
                except OSError as error:
                    assert error.errno == errno.EPERM
                else:
                    raise AssertionError('Sealed packet allowed mutation')
        try:
            os.fstat(fd)
        except OSError as error:
            assert error.errno == errno.EBADF
        else:
            raise AssertionError('Packet FD not closed')
        assert set(os.listdir('/proc/self/fd')) == before
        checks.append('exact header/body/EOF, four seals, close: ' + str(checkpoint))

    consumer = '''import sys,hashlib,json
header=sys.stdin.buffer.read(65)
digest=hashlib.sha256();count=0
while data:=sys.stdin.buffer.read(65536):count+=len(data);digest.update(data)
print(json.dumps({"header":header.decode("ascii"),"bytes":count,"sha256":digest.hexdigest(),"eof":sys.stdin.buffer.read(1)==b""}))
'''
    with host.restore_packet(original, 'a' * 64, expected_sha256=expected) as fd:
        response = process_run([sys.executable, '-c', consumer], timeout=10, stdin=fd)
        assert response.returncode == 0 and not response.stderr, response
        received = json.loads(response.stdout)
        assert received == {'header': 'a' * 64 + '\n', 'bytes': size,
                            'sha256': expected, 'eof': True}
    checks.append('actual owned-process helper preserves sealed stdin header/body/EOF')

    refused('production digest refuses public fixture', original)
    refused('wrong digest', original, expected_sha256='0' * 64)
    for value in ('A' * 64, 'a' * 63, None, b'a' * 64):
        refused('invalid expected digest ' + repr(value), original, expected_sha256=value)
    link = fixture_home / 'symlink'
    link.symlink_to(original)
    refused('symlink original', link, expected_sha256=expected)
    hardlink = fixture_home / 'hardlink'
    os.link(original, hardlink)
    refused('multiply linked original', original, expected_sha256=expected)
    hardlink.unlink()
    original.chmod(0o600)
    refused('writable original', original, expected_sha256=expected)
    with original.open('r+b') as stream:
        stream.truncate(size - 1)
    original.chmod(0o400)
    refused('short original', original, expected_sha256=expected)
    original.chmod(0o600)
    with original.open('r+b') as stream:
        stream.truncate(size + 1)
    original.chmod(0o400)
    refused('oversized original', original, expected_sha256=expected)
    refused('directory original', fixture_home, expected_sha256=expected)
    fifo = fixture_home / 'fifo'
    os.mkfifo(fifo, 0o400)
    probe = '''import sys
sys.dont_write_bytecode=True
sys.path.insert(0,sys.argv[1])
from shiba_ufs_filesystem_host import restore_packet
try:
    with restore_packet(sys.argv[2],expected_sha256=sys.argv[3]):
        raise AssertionError("Accepted FIFO original")
except ValueError:
    print("FIFO_REFUSED")
'''
    response = process_run([sys.executable, '-c', probe,
                            str(Path(__file__).resolve().parents[1] / 'tools'),
                            str(fifo), expected], timeout=2)
    assert response.returncode == 0 and response.stdout == b'FIFO_REFUSED\n' and not response.stderr
    checks.append('private FIFO refused before a blocking data open')

print(json.dumps({'controls_passed': len(checks), 'full_packet_positive_cases': 3,
                  'scope': 'real private RAM files/sealed memfd/owned child stdin; public fixture only, no backup/network/device'}))
