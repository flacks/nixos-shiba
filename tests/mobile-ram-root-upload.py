"""Real local file/hash/state behavior, with only the SSH boundary modeled."""
from pathlib import Path
import hashlib
import importlib.util
import json
import tempfile
from unittest.mock import patch
import os
import stat

repo = Path(__file__).resolve().parents[1]
module_path = repo / 'tools/mobile-ram-root-upload.py'
assert module_path.is_file(), 'Authenticated streaming RAM-root uploader is missing'
spec = importlib.util.spec_from_file_location('ram_upload', module_path)
upload = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upload)

ATTEMPT = 'a' * 64
GENERATION = '/nix/store/' + '1' * 32 + '-nixos-system-shiba'


class FakeSSH:
    def __init__(self):
        self.calls = []
        self.payload = None
        self.completion = None

    def call(self, operation, script, *, source=None, data=None, timeout):
        self.calls.append(operation)
        assert timeout > 0
        if operation == 'ready':
            return json.dumps(dict(protocol=1, attemptId=ATTEMPT, maximumBytes=1048576,
                                   deliverySeconds=900, uploadPath=upload.UPLOAD,
                                   receiptPath=upload.RECEIPT, sourcePath=upload.SOURCE)).encode()
        if operation == 'payload':
            assert source is not None and data is None
            self.payload = source.read()
            return b''
        if operation == 'completion':
            assert self.payload is not None and source is None
            self.completion = json.loads(data)
            return b''
        raise AssertionError('Unexpected SSH operation')


with tempfile.TemporaryDirectory(prefix='shiba-upload-test-') as directory:
    root = Path(directory)
    image = root / 'root.luks'
    payload = b'LUKS\xba\xbe\0\2' + b'x' * (4096 - 8)  # Format tag fixture, not cryptsetup proof.
    image.write_bytes(payload)
    image.chmod(0o400)
    digest = hashlib.sha256(payload).hexdigest()
    ssh = FakeSSH()
    result = upload.upload(image=image, expected_sha256=digest, generation=GENERATION,
                           expected_attempt=ATTEMPT, record=root / 'state.json', transport=ssh)
    assert ssh.calls == ['ready', 'payload', 'ready', 'completion']
    assert ssh.payload == payload
    assert ssh.completion == dict(protocol=1, attemptId=ATTEMPT, bytes=4096,
                                  sha256=digest, generation=GENERATION)
    state = json.loads((root / 'state.json').read_text())
    assert state['phase'] == 'completion-submitted' and state['payload_admitted'] and state['completion_admitted']
    assert result['receiver_verified'] is False and state['receiver_verified'] is False
    print('PASS frozen LUKS2-tagged FD streams before same-attempt completion publication')


def refusal(name, mutate=None, ssh_type=FakeSSH, digest_override=None, expected_calls=None):
    with tempfile.TemporaryDirectory(prefix='shiba-upload-refusal-') as directory:
        root = Path(directory)
        image = root / 'root.luks'
        payload = b'LUKS\xba\xbe\0\2' + b'x' * (4096 - 8)
        image.write_bytes(payload)
        image.chmod(0o400)
        if mutate:
            mutate(image)
        ssh = ssh_type()
        ssh.image = image
        failed = False
        try:
            upload.upload(image=image, expected_sha256=digest_override or hashlib.sha256(payload).hexdigest(),
                          generation=GENERATION, expected_attempt=ATTEMPT, record=root / 'state.json', transport=ssh)
        except (upload.UploadError, OSError, ValueError):
            failed = True
        assert failed, name + ' was accepted'
        state = json.loads((root / 'state.json').read_text())
        assert state['phase'] == 'failed' and not state['receiver_verified']
        if expected_calls is not None:
            assert ssh.calls == expected_calls, (name, ssh.calls)
        assert len([x for x in ssh.calls if x == 'payload']) <= 1
        assert len([x for x in ssh.calls if x == 'completion']) <= 1
        if 'completion' not in ssh.calls:
            assert not state['completion_admitted']
        print('PASS ' + name + ' preserves failed state without write retries')


refusal('wrong local hash', digest_override='0' * 64, expected_calls=[])
refusal('writable ciphertext', mutate=lambda path: path.chmod(0o600), expected_calls=[])


class WrongNonce(FakeSSH):
    def call(self, operation, script, **kwargs):
        raw = super().call(operation, script, **kwargs)
        if operation == 'ready':
            value = json.loads(raw)
            value['attemptId'] = 'b' * 64
            return json.dumps(value).encode()
        return raw


refusal('foreign attempt', ssh_type=WrongNonce, expected_calls=['ready'])


class TransferFailure(FakeSSH):
    def call(self, operation, script, **kwargs):
        result = super().call(operation, script, **kwargs)
        if operation == 'payload':
            raise upload.UploadError('modeled ambiguous SSH failure after input consumption')
        return result


refusal('ambiguous payload failure', ssh_type=TransferFailure, expected_calls=['ready', 'payload'])


class Restarted(FakeSSH):
    def call(self, operation, script, **kwargs):
        raw = super().call(operation, script, **kwargs)
        if operation == 'ready' and self.payload is not None:
            value = json.loads(raw)
            value['attemptId'] = 'b' * 64
            return json.dumps(value).encode()
        return raw


refusal('receiver restart', ssh_type=Restarted, expected_calls=['ready', 'payload', 'ready'])


class MutatedInput(FakeSSH):
    def call(self, operation, script, **kwargs):
        result = super().call(operation, script, **kwargs)
        if operation == 'payload':
            self.image.chmod(0o600)
            self.image.write_bytes(b'changed' + self.payload[7:])
            self.image.chmod(0o400)
        return result


refusal('changed input', ssh_type=MutatedInput, expected_calls=['ready', 'payload'])


class CompletionFailure(FakeSSH):
    def call(self, operation, script, **kwargs):
        result = super().call(operation, script, **kwargs)
        if operation == 'completion':
            raise upload.UploadError('modeled ambiguous completion failure')
        return result


refusal('ambiguous completion failure', ssh_type=CompletionFailure,
        expected_calls=['ready', 'payload', 'ready', 'completion'])


with tempfile.TemporaryDirectory(prefix='shiba-ssh-options-') as directory:
    root = Path(directory)
    known = root / 'known hosts'
    known.write_text('fixture host key\n')
    ssh = upload.SSH('172.16.88.2', known, root / 'owner-key')
    seen = []

    def run(command, **kwargs):
        seen.append((command, kwargs))
        return type('Result', (), dict(returncode=0, stdout=b'ok', stderr=b''))()

    with patch.object(upload.subprocess, 'run', run):
        assert ssh.call('completion', upload.SEND_COMPLETION, data=b'{}', timeout=10) == b'ok'
    command, kwargs = seen[0]
    assert command[:4] == ['ssh', '-F', '/dev/null', '-T']
    assert 'StrictHostKeyChecking=yes' in command and 'BatchMode=yes' in command
    assert any(x.startswith('UserKnownHostsFile="') for x in command)
    assert command[-2] == 'root@172.16.88.2' and command[-1] == upload.SEND_COMPLETION
    assert kwargs['input'] == b'{}' and kwargs['timeout'] == 10
    print('PASS explicit pinned SSH identity/host-key policy and argv-only client invocation')


with tempfile.TemporaryDirectory(prefix='shiba-durable-admission-') as directory:
    root = Path(directory)
    image = root / 'root.luks'
    data = b'LUKS\xba\xbe\0\2' + b'x' * (4096 - 8)
    image.write_bytes(data)
    image.chmod(0o400)
    events = []
    actual_sync = os.fsync

    def synced(fd):
        events.append('directory-sync' if stat.S_ISDIR(os.fstat(fd).st_mode) else 'file-sync')
        actual_sync(fd)

    class DurableSSH(FakeSSH):
        def call(self, operation, script, **kwargs):
            if operation in ['payload', 'completion']:
                assert events and events[-1] == 'directory-sync', 'Admission was not durably renamed before SSH mutation'
            return super().call(operation, script, **kwargs)

    with patch.object(upload.os, 'fsync', synced):
        upload.upload(image=image, expected_sha256=hashlib.sha256(data).hexdigest(), generation=GENERATION,
                      expected_attempt=ATTEMPT, record=root / 'state.json', transport=DurableSSH())
    print('PASS durable admission directory sync precedes each remote write')
