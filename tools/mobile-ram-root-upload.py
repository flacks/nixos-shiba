"""Stream one frozen encrypted system into an authenticated RAM-root receiver.

Completion submission is not receiver verification, LUKS unlock or a boot proof.
There are no write retries or cleanup commands after an ambiguous SSH failure.
"""
from pathlib import Path
import argparse
import hashlib
import ipaddress
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time


DIRECTORY = '/run/shiba-ram-root'
UPLOAD = DIRECTORY + '/payload.luks'
RECEIPT = DIRECTORY + '/complete.json'
SOURCE = DIRECTORY + '/root.luks'
MAXIMUM_BYTES = 3 * 1024**3
READ_READY = 'exec head -c 2049 /run/shiba-ram-root/ready.json'
SEND_PAYLOAD = '''set -eu
umask 077
mkdir -m 0700 /run/shiba-ram-root/transfer
cat > /run/shiba-ram-root/transfer/payload
chmod 0400 /run/shiba-ram-root/transfer/payload
ln -T /run/shiba-ram-root/transfer/payload /run/shiba-ram-root/payload.luks
rm /run/shiba-ram-root/transfer/payload
'''
SEND_COMPLETION = '''set -eu
umask 077
test -d /run/shiba-ram-root/transfer
test ! -e /run/shiba-ram-root/complete.json
test ! -L /run/shiba-ram-root/complete.json
set -C
cat > /run/shiba-ram-root/transfer/complete
chmod 0400 /run/shiba-ram-root/transfer/complete
mv -T -n /run/shiba-ram-root/transfer/complete /run/shiba-ram-root/complete.json
test ! -e /run/shiba-ram-root/transfer/complete
rmdir /run/shiba-ram-root/transfer
'''


class UploadError(RuntimeError):
    pass


class State:
    def __init__(self, path, values):
        self.path = Path(path)
        self.values = values
        # Reserve the record before any admission. Never replace an old run.
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as output:
            json.dump(values, output)
            output.flush()
            os.fsync(output.fileno())
        self.sync_directory()

    def sync_directory(self):
        fd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def update(self, **values):
        self.values.update(values)
        fd, name = tempfile.mkstemp(prefix='.' + self.path.name + '-', dir=self.path.parent)
        try:
            with os.fdopen(fd, 'w') as output:
                json.dump(self.values, output, indent=2)
                output.write('\n')
                output.flush()
                os.fsync(output.fileno())
            os.replace(name, self.path)
            self.sync_directory()
        finally:
            if os.path.exists(name):
                os.unlink(name)


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def frozen(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o222:
        raise UploadError('Ciphertext must be a read-only regular file with one link')
    if not 0 < info.st_size <= MAXIMUM_BYTES or info.st_size % 4096:
        raise UploadError('Ciphertext size exceeds the aligned RAM policy')


def ready_message(raw, attempt, size):
    if not 0 < len(raw) <= 2048:
        raise UploadError('Receiver readiness exceeds its bound')
    value = json.loads(raw)
    expected = {'protocol', 'attemptId', 'maximumBytes', 'deliverySeconds', 'uploadPath', 'receiptPath', 'sourcePath'}
    if not isinstance(value, dict) or set(value) != expected or type(value['protocol']) is not int or value['protocol'] != 1:
        raise UploadError('Unsupported receiver readiness')
    if value['attemptId'] != attempt:
        raise UploadError('Receiver attempt changed or does not match')
    if type(value['maximumBytes']) is not int or not size <= value['maximumBytes'] <= MAXIMUM_BYTES:
        raise UploadError('Ciphertext does not fit receiver policy')
    if type(value['deliverySeconds']) is not int or not 1 <= value['deliverySeconds'] <= 900:
        raise UploadError('Invalid receiver deadline')
    if (value['uploadPath'], value['receiptPath'], value['sourcePath']) != (UPLOAD, RECEIPT, SOURCE):
        raise UploadError('Receiver paths do not match this protocol')
    return value


def upload(*, image, expected_sha256, generation, expected_attempt, record, transport, seconds=550):
    if not re.fullmatch(r'[0-9a-f]{64}', expected_sha256) or not re.fullmatch(r'[0-9a-f]{64}', expected_attempt):
        raise UploadError('Expected ciphertext hash and attempt ID must be lowercase SHA256-shaped values')
    if not re.fullmatch(r'/nix/store/[0-9a-z]{32}-nixos-system-[A-Za-z0-9+._-]+', generation):
        raise UploadError('Expected system generation is invalid')
    if type(seconds) is not int or not 1 <= seconds <= 850:
        raise UploadError('Host operation budget must be 1-850 seconds')
    state = State(record, dict(protocol=1, phase='preflight', image=str(image), sha256=expected_sha256,
                               generation=generation, attemptId=expected_attempt, payload_admitted=False,
                               completion_admitted=False, receiver_verified=False))
    deadline = time.monotonic() + seconds

    def budget(limit=None):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise UploadError('Host upload deadline expired')
        return min(remaining, limit) if limit else remaining

    try:
        before = os.lstat(image)
        frozen(before)
        fd = os.open(image, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, 'rb', buffering=0) as source:
            opened = os.fstat(source.fileno())
            frozen(opened)
            if identity(opened) != identity(before):
                raise UploadError('Ciphertext changed before open')
            if source.read(8) != b'LUKS\xba\xbe\0\2':
                raise UploadError('Input does not have the LUKS2 format tag')
            source.seek(0)
            digest = hashlib.sha256()
            while True:
                budget()
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
            if digest.hexdigest() != expected_sha256 or identity(os.fstat(source.fileno())) != identity(opened):
                raise UploadError('Frozen ciphertext hash or identity changed')
            size = opened.st_size
            source.seek(0)
            first = ready_message(transport.call('ready', READ_READY, timeout=budget(15)), expected_attempt, size)
            state.update(phase='payload-admitted', bytes=size, payload_admitted=True)
            transport.call('payload', SEND_PAYLOAD, source=source, timeout=budget())
            if source.tell() != size or identity(os.fstat(source.fileno())) != identity(opened):
                raise UploadError('Ciphertext changed or was not completely consumed')
            second = ready_message(transport.call('ready', READ_READY, timeout=budget(15)), expected_attempt, size)
            if second != first:
                raise UploadError('Receiver policy changed during transfer')
            completion = dict(protocol=1, attemptId=expected_attempt, bytes=size,
                              sha256=expected_sha256, generation=generation)
            data = json.dumps(completion, separators=(',', ':')).encode()
            state.update(phase='completion-admitted', completion_admitted=True)
            transport.call('completion', SEND_COMPLETION, data=data, timeout=budget(30))
            state.update(phase='completion-submitted')
            return state.values
    except BaseException as error:
        state.update(phase='failed', error=type(error).__name__ + ': ' + str(error)[:2048])
        raise


class SSH:
    def __init__(self, host, known_hosts, identity_file=None, port=22):
        host = str(ipaddress.IPv4Address(host))
        known_hosts = Path(known_hosts).expanduser().absolute()
        if not known_hosts.is_file() or '\n' in str(known_hosts) or not 1 <= port <= 65535:
            raise UploadError('A pinned known-hosts file and valid port are required')
        quoted = '"' + str(known_hosts).replace('\\', '\\\\').replace('"', '\\"') + '"'
        self.command = ['ssh', '-F', '/dev/null', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                        '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'UserKnownHostsFile=' + quoted,
                        '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=2',
                        '-p', str(port)]
        if identity_file:
            self.command += ['-o', 'IdentitiesOnly=yes', '-i', str(Path(identity_file).expanduser().absolute())]
        self.command += ['root@' + host]

    def call(self, operation, script, *, source=None, data=None, timeout):
        result = subprocess.run(self.command + [script], stdin=source, input=data,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        if result.returncode:
            raise UploadError('SSH ' + operation + ' failed: ' + result.stderr[-2048:].decode(errors='replace'))
        return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--generation', required=True)
    parser.add_argument('--attempt-id', required=True)
    parser.add_argument('--record', required=True, type=Path)
    parser.add_argument('--known-hosts', required=True, type=Path)
    parser.add_argument('--identity', type=Path)
    parser.add_argument('--host', default='172.16.88.2')
    parser.add_argument('--port', type=int, default=22)
    parser.add_argument('--seconds', type=int, default=550)
    args = parser.parse_args()
    transport = SSH(args.host, args.known_hosts, args.identity, args.port)
    result = upload(image=args.image, expected_sha256=args.sha256, generation=args.generation,
                    expected_attempt=args.attempt_id, record=args.record, transport=transport, seconds=args.seconds)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (UploadError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
