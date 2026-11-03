"""Privileged fixture with owned systemd lifetime and only disposable RAM data.

Run with sudo -n python3 -I. The directory control can target the frozen old
module without executing its formatter: --directory-only --builder PATH.
"""
from pathlib import Path
from types import SimpleNamespace
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid


REPO = Path(__file__).resolve().parents[1]
OPERATOR = int(os.environ.get('SUDO_UID', os.getuid()))
GROUP = int(os.environ.get('SUDO_GID', os.getgid()))
GENERATION = '/nix/store/' + '1' * 32 + '-nixos-system-shiba-fixture'
UNIT_GATE = r'''
import json,os,sys
temporary=sys.argv[1]+'.'+sys.argv[2]
fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
with os.fdopen(fd,'w') as out:
 json.dump(dict(pid=os.getpid(),unit=sys.argv[2]),out);out.flush();os.fsync(out.fileno())
os.rename(temporary,sys.argv[1])
if sys.stdin.buffer.readline(4)!=b'GO\n':raise SystemExit(75)
os.execv(sys.argv[3],sys.argv[3:])
'''


def show_unit(unit):
    result = subprocess.run(['systemctl', 'show', unit, '--property=LoadState,ActiveState,MainPID,ControlGroup'],
                            capture_output=True, text=True, timeout=10)
    return dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)


def retire_unit(unit):
    group = Path('/sys/fs/cgroup/system.slice') / unit
    subprocess.run(['systemctl', 'stop', '--no-block', unit], capture_output=True, timeout=10)
    deadline = time.monotonic() + 20
    while True:
        state = show_unit(unit)
        control = state.get('ControlGroup')
        if control and control != '/system.slice/' + unit:
            raise RuntimeError('Unexpected owned unit cgroup')
        events = group / 'cgroup.events'
        empty = not group.exists() or (events.exists() and 'populated 0' in events.read_text().splitlines())
        inactive = state.get('LoadState') == 'not-found' or state.get('ActiveState') in ('inactive', 'failed')
        if inactive and state.get('MainPID', '0') == '0' and empty:
            return dict(unit=unit, retired=True, state=state, cgroup=str(group))
        if time.monotonic() >= deadline:
            raise RuntimeError('Owned privileged unit did not retire; fixture retained')
        time.sleep(0.05)


def run_owned(root, name, command, client_budget=400):
    info, parent = root.lstat(), root.parent.stat()
    if (root.parent != Path('/dev/shm') or info.st_uid != 0 or info.st_mode & 0o022
            or not stat.S_ISDIR(info.st_mode) or parent.st_uid != 0 or not parent.st_mode & stat.S_ISVTX):
        raise RuntimeError('Supervisor namespace must be root-owned under sticky /dev/shm')
    unit = 'shiba-image-fixture-' + uuid.uuid4().hex + '.service'
    ready = root / (name + '.ready')
    with (root / (name + '.claim')).open('xb') as claim:
        claim.write(unit.encode())
        claim.flush()
        os.fsync(claim.fileno())
    before = show_unit(unit)
    if before.get('LoadState') != 'not-found':
        raise RuntimeError('Unique privileged fixture unit already exists')
    launch = ['systemd-run', '--quiet', '--wait', '--pipe', '--collect', '--unit', unit,
              '--slice=system.slice', '-p', 'Type=exec', '-p', 'KillMode=control-group',
              '-p', 'RuntimeMaxSec=360s', '-p', 'TimeoutStopSec=10s', '-p', 'Restart=no',
              '--setenv=PATH=/run/current-system/sw/bin',
              '--setenv=SUDO_UID=' + str(OPERATOR), '--setenv=SUDO_GID=' + str(GROUP),
              sys.executable, '-I', '-c', UNIT_GATE, str(ready), unit, *command]
    record = dict(unit=unit, command=launch, start_acknowledged=False, command_admitted=False,
                  exit='startup-unacknowledged')
    retirement_error = None
    with (root / (name + '.stdout')).open('xb') as out, (root / (name + '.stderr')).open('xb') as err:
        process = subprocess.Popen(launch, stdin=subprocess.PIPE, stdout=out, stderr=err, start_new_session=True)
        try:
            deadline = time.monotonic() + 30
            while True:
                if ready.exists():
                    ready_info = ready.lstat()
                    if not stat.S_ISREG(ready_info.st_mode) or ready_info.st_uid != 0 or ready_info.st_nlink != 1:
                        raise RuntimeError('Invalid startup acknowledgment')
                    acknowledgment = json.loads(ready.read_text())
                    state = show_unit(unit)
                    if (acknowledgment['unit'] == unit and state.get('LoadState') == 'loaded'
                            and state.get('ActiveState') == 'active'
                            and state.get('MainPID') == str(acknowledgment['pid'])
                            and state.get('ControlGroup') == '/system.slice/' + unit):
                        record.update(start_acknowledged=True, acknowledgment=acknowledgment)
                        break
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError('Unit startup was not acknowledged; no formatter admission')
                time.sleep(0.05)
            record['command_admitted'] = True
            process.stdin.write(b'GO\n')
            process.stdin.flush()
            process.stdin.close()
            record['exit'] = process.wait(timeout=client_budget)
        except subprocess.TimeoutExpired:
            record['exit'] = 'timeout'
        finally:
            # Seal further startup admission, then kill/reap the submitting
            # client before accepting any unit-retirement observation.
            if not process.stdin.closed:
                try:
                    process.stdin.close()
                except BrokenPipeError:
                    pass
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=10)
            try:
                if record['start_acknowledged']:
                    record['retirement'] = retire_unit(unit)
                else:
                    subprocess.run(['systemctl', 'stop', '--no-block', unit], capture_output=True, timeout=10)
                    record['retirement_uncertain'] = True
                    raise RuntimeError('Unacknowledged launch retained; absence is not retirement proof')
            except BaseException as error:
                retirement_error = error
                record['retirement_error'] = type(error).__name__ + ': ' + str(error)
            (root / (name + '.record.json')).write_text(json.dumps(record, indent=2) + '\n')
    if retirement_error:
        raise retirement_error
    return record, (root / (name + '.stderr')).read_text()


def mkdir_operator(parent, name):
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        child = os.fork()
        if child == 0:
            try:
                os.setgroups([])
                os.setgid(GROUP)
                os.setuid(OPERATOR)
                os.mkdir(name, mode=0o700, dir_fd=fd)
                os._exit(0)
            except BaseException:
                os._exit(1)
        result, status = os.waitpid(child, 0)
        assert result == child and os.waitstatus_to_exitcode(status) == 0
    finally:
        os.close(fd)


def directory_control(root, builder_path, protected):
    spec = importlib.util.spec_from_file_location('image_builder', builder_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output, moved = root / 'output', root / 'moved'
    outside = protected / 'outside'
    mkdir_operator(root, output.name)
    outside.mkdir(mode=0o700)
    sentinel = outside / 'manifest.json'
    sentinel.write_bytes(b'outside sentinel\n')
    worker = module.Builder(SimpleNamespace(source=Path('/unused'), sha256='0' * 64,
                                            generation=GENERATION, output=output, seconds=300))
    worker.parent_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    worker.output_fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY)
    parent, current = os.fstat(worker.parent_fd), os.fstat(worker.output_fd)
    worker.parent_identity = (parent.st_dev, parent.st_ino)
    worker.output_identity = (current.st_dev, current.st_ino)
    worker.reserved = True
    worker.save('prepared')
    child = os.fork()
    if child == 0:
        os.setgroups([])
        os.setgid(GROUP)
        os.setuid(OPERATOR)
        os.rename(output, moved)
        os.symlink(outside, output)
        os._exit(0)
    result, status = os.waitpid(child, 0)
    assert result == child and os.waitstatus_to_exitcode(status) == 0
    data = os.memfd_create('directory-control', os.MFD_CLOEXEC)
    try:
        os.write(data, b'owned bytes')
        worker.save('after-path-substitution')
        worker.publish_file('root.luks', data, 11)
        assert sentinel.read_bytes() == b'outside sentinel\n', 'Privileged manifest redirected outside reserved inode'
        assert not (outside / 'root.luks').exists(), 'Privileged payload redirected outside reserved inode'
        assert (moved / 'root.luks').read_bytes() == b'owned bytes'
        try:
            worker.confirm_output_name()
        except RuntimeError:
            pass
        else:
            raise RuntimeError('Replaced output pathname accepted at success boundary')
    finally:
        os.close(data)
        os.close(worker.output_fd)
        os.close(worker.parent_fd)
    print('PASS actual operator rename/symlink cannot redirect privileged output or satisfy final namespace check')


def pre_capture_control(root, builder_path, protected):
    spec = importlib.util.spec_from_file_location('image_builder_pre_capture', builder_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    private = protected / 'private-source'
    private.mkdir(mode=0o700)
    (private / 'manifest.json').write_bytes(b'private sentinel\n')
    os.rename(private, root / 'private')
    output = root / 'pre-output'
    worker = module.Builder(SimpleNamespace(source=Path('/unused'), sha256='0' * 64,
                                            generation=GENERATION, output=output, seconds=300))
    original_open = os.open
    injected = False

    def replacement(name, flags, *args, **kwargs):
        nonlocal injected
        if (not injected and name == output.name and flags & os.O_DIRECTORY
                and kwargs.get('dir_fd') == worker.parent_fd):
            injected = True
            child = os.fork()
            if child == 0:
                os.setgroups([])
                os.setgid(GROUP)
                os.setuid(OPERATOR)
                os.rename(output, root / 'pre-created')
                os.rename(root / 'private', output)
                os._exit(0)
            result, status = os.waitpid(child, 0)
            assert result == child and os.waitstatus_to_exitcode(status) == 0
        return original_open(name, flags, *args, **kwargs)

    module.os.open = replacement
    try:
        try:
            worker.reserve_output()
        except RuntimeError as error:
            assert 'operator-owned' in str(error)
        else:
            raise RuntimeError('Substituted root-owned directory was accepted before capture')
        assert injected and output.stat().st_uid == 0
        assert (output / 'manifest.json').read_bytes() == b'private sentinel\n'
        assert not (output / '.transaction').exists()
    finally:
        module.os.open = original_open
        for fd in [worker.output_fd, worker.parent_fd]:
            if fd is not None:
                os.close(fd)
    print('PASS actual pre-capture root-private directory substitution is refused without write or chown')


def unit_timeout_control(root):
    # Deliberately expire this client while a setsid descendant is alive. The
    # normal formatter client budget is 360s, above its 300s + cleanup reserve.
    code = ('import os,time; from pathlib import Path; child=os.fork(); '
            '\nif child==0:\n os.setsid(); Path(' + repr(str(root / 'descendant-pid')) +
            ').write_text(str(os.getpid())); time.sleep(120)\nelse: time.sleep(120)\n')
    result, _ = run_owned(root, 'client-timeout', [sys.executable, '-I', '-c', code], client_budget=1)
    assert result['exit'] == 'timeout' and result['retirement']['retired']
    assert result['start_acknowledged'] and result['command_admitted']
    assert (root / 'descendant-pid').exists()
    print('UNIT_LIFETIME ' + json.dumps({k: v for k, v in result.items() if k != 'command'}, sort_keys=True))
    print('PASS expired client retires its privileged unit including setsid descendant before continuing')


def main():
    if os.geteuid() != 0 or OPERATOR == 0:
        raise RuntimeError('Run with sudo -n python3 -I from the operator account')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory-only', action='store_true')
    parser.add_argument('--lifetime-only', action='store_true')
    parser.add_argument('--builder', type=Path, default=REPO / 'tools/mobile-ram-root-image.py')
    args = parser.parse_args()
    root = Path(tempfile.mkdtemp(prefix='shiba-image-test-', dir='/dev/shm'))
    root.chmod(0o711)
    operator = root / 'operator'
    operator.mkdir(mode=0o700)
    fd = os.open(operator, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(fd, OPERATOR, GROUP)
    finally:
        os.close(fd)
    try:
        if args.lifetime_only:
            unit_timeout_control(root)
        else:
            directory_control(operator, args.builder, root)
            pre_capture_control(operator, args.builder, root)
        if not args.directory_only and not args.lifetime_only:
            unit_timeout_control(root)
            source = root / 'fixture.ext4'
            with source.open('xb') as output:
                output.truncate(64 * 1024**2)
            subprocess.run(['mkfs.ext4', '-q', '-U', '44444444-4444-4444-8888-888888888888',
                            '-E', 'lazy_itable_init=0,lazy_journal_init=0,nodiscard', str(source)], check=True)
            source.chmod(0o400)
            stored = subprocess.check_output(['nix-store', '--add', str(source)], text=True).strip()
            digest = hashlib.file_digest(source.open('rb'), 'sha256').hexdigest()
            command = [sys.executable, '-I', str(args.builder), '--source', stored, '--sha256', digest,
                       '--generation', GENERATION, '--seconds', '300']
            target = operator / 'accepted'
            result, stderr = run_owned(root, 'accepted', command + ['--output', str(target)])
            assert result['exit'] == 0, stderr
            record = json.loads((target / 'manifest.json').read_text())
            assert record['phase'] == 'complete' and record['mapping_retired'] and record['loops_retired']
            assert record['plaintext_sha256'] == digest and record['generation'] == GENERATION
            image = target / 'root.luks'
            assert image.stat().st_size == 80 * 1024**2 and image.stat().st_nlink == 1
            assert stat.S_IMODE(image.stat().st_mode) == 0o400 and image.stat().st_uid == OPERATOR
            with image.open('rb') as data:
                assert data.read(8) == b'LUKS\xba\xbe\0\2'
            assert hashlib.file_digest(image.open('rb'), 'sha256').hexdigest() == record['ciphertext_sha256']
            key = target / 'test-key'
            assert re.fullmatch(rb'[0-9a-f]{64}', key.read_bytes())
            assert stat.S_IMODE(key.stat().st_mode) == 0o400
            before = (target / 'manifest.json').read_bytes()
            duplicate, error = run_owned(root, 'duplicate', command + ['--output', str(target)])
            assert duplicate['exit'] == 1 and 'Operator could not reserve a new output directory' in error
            assert (target / 'manifest.json').read_bytes() == before
            wrong = command.copy()
            wrong[wrong.index('--sha256') + 1] = '0' * 64
            rejected, error = run_owned(root, 'wrong-hash', wrong + ['--output', str(operator / 'wrong-hash')])
            assert rejected['exit'] == 1 and 'Frozen filesystem identity/hash mismatch' in error
            assert not (operator / 'wrong-hash').exists()
            print('UNIT_RETIREMENTS ' + json.dumps([result['retirement'], duplicate['retirement'], rejected['retirement']], sort_keys=True))
            print('PASS real RAM LUKS2 copy/reopen/hash/fsck/retirement and no-overwrite/hash refusal')
    except BaseException:
        print('Retained fixture: ' + str(root))
        raise
    else:
        shutil.rmtree(root)


if __name__ == '__main__':
    main()
