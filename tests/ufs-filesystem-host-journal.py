"""Real one-use journal filesystem controls; no transport or target actions."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import errno
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import shiba_ufs_host_journal as journal

checks = []
plan = 'a' * 64


def refused(label, function, errors=(ValueError, OSError)):
    try:
        function()
    except errors:
        checks.append(label)
    else:
        raise AssertionError('Accepted invalid journal operation: ' + label)


with tempfile.TemporaryDirectory(prefix='shiba-host-journal-', dir='/dev/shm') as temporary:
    fixture_home = Path(temporary)
    path = fixture_home / 'run'
    before = set(os.listdir('/proc/self/fd'))
    with journal.HostJournal.create(path, plan) as log:
        assert log.state('gate-boot') == 'new'
        log.consume('gate-boot')
        assert log.consumed('gate-boot') and log.state('gate-boot') == 'reserved'
        refused('unknown response never permits repeat', lambda: log.consume('gate-boot'), (FileExistsError,))
        assert log.outcome('gate-boot') is None
        log.record_outcome('gate-boot', {'exit': 0, 'evidence': 'model-only'})
        assert log.state('gate-boot') == 'observed'
        assert log.outcome('gate-boot') == {'exit': 0, 'evidence': 'model-only'}
        refused('observation cannot overwrite old outcome', lambda: log.record_outcome('gate-boot', {'exit': 1}), (FileExistsError,))
        refused('no result without intent', lambda: log.record_outcome('restore-upload', {'exit': 0}))
        for action in ('', '../gate-boot', 'gate-boot/other', None, 'unknown', 'x' * 100):
            refused('invalid action ' + repr(action), lambda action=action: log.consume(action))
        log.consume('restore-upload')
        refused('oversized result', lambda: log.record_outcome('restore-upload', {'data': 'x' * 8192}))
        refused('nonfinite result', lambda: log.record_outcome('restore-upload', {'data': float('nan')}))
        assert log.state('restore-upload') == 'reserved'
    assert set(os.listdir('/proc/self/fd')) == before
    checks.append('FDs close after create/consume/observe')

    with journal.HostJournal.open(path, plan) as log:
        assert log.state('gate-boot') == 'observed' and log.state('restore-upload') == 'reserved'
        refused('restart cannot repeat upload', lambda: log.consume('restore-upload'), (FileExistsError,))
    checks.append('reopened journal preserves consumption')

    failed = fixture_home / 'parent-sync-failed'
    real_fsync = os.fsync
    parent_identity = (fixture_home.stat().st_dev, fixture_home.stat().st_ino)
    def parent_fsync_fails(fd):
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) == parent_identity:
            raise OSError(errno.EIO, 'modeled parent fsync failure')
        return real_fsync(fd)
    with patch.object(journal.os, 'fsync', parent_fsync_fails):
        refused('create requires parent durability', lambda: journal.HostJournal.create(failed, plan))
    def reopen_failed():
        with journal.HostJournal.open(failed, plan) as log:
            log.consume('gate-boot')
    refused('failed parent fsync cannot reopen a ready run', reopen_failed)
    assert not (failed / 'anchor.json').exists()
    checks.append('reopenable anchor follows successful parent fsync')
    refused('create never resets existing run', lambda: journal.HostJournal.create(path, plan), (FileExistsError,))
    refused('wrong plan cannot reopen', lambda: journal.HostJournal.open(path, 'b' * 64))
    for value in ('A' * 64, 'a' * 63, None):
        refused('bad plan digest ' + repr(value), lambda value=value: journal.HostJournal.create(fixture_home / 'bad', value))

    # Simulate an interrupted intent write. Presence consumes the action even
    # though its body is unusable; no cleanup or restart erases it.
    broken = path / 'filesystem-boot.intent.json'
    broken.write_bytes(b'{"kind":'); broken.chmod(0o400)
    with journal.HostJournal.open(path, plan) as log:
        assert log.consumed('filesystem-boot') and log.state('filesystem-boot') == 'ambiguous'
        refused('partial intent cannot repeat', lambda: log.consume('filesystem-boot'), (FileExistsError,))
        refused('partial intent cannot acquire a result', lambda: log.record_outcome('filesystem-boot', {'exit': 0}))
    assert broken.read_bytes() == b'{"kind":'
    checks.append('partial intent retained unchanged')

    # O_EXCL arbitrates separate owners of the same run, without relying on
    # Python's state in a particular caller or on a result arriving.
    def contender(_):
        with journal.HostJournal.open(path, plan) as log:
            try:
                log.consume('rescue-upload')
            except FileExistsError:
                return 'already-consumed'
            return 'consumed'
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(contender, range(2))) == ['already-consumed', 'consumed']
    checks.append('two journal owners admit one action only')

    link = fixture_home / 'run-link'; link.symlink_to(path, target_is_directory=True)
    refused('symlink journal root', lambda: journal.HostJournal.open(link, plan))
    path.chmod(0o770)
    refused('shared journal root', lambda: journal.HostJournal.open(path, plan))
    path.chmod(0o700)
    with journal.HostJournal.open(path, plan) as log:
        fifo = path / 'rescue-boot.intent.json'; os.mkfifo(fifo, 0o400)
        assert log.consumed('rescue-boot') and log.state('rescue-boot') == 'ambiguous'
        refused('FIFO marker still consumes action', lambda: log.consume('rescue-boot'), (FileExistsError,))
    checks.append('special marker never opened for data')

    orphan = path / 'gate-read.outcome.json'
    orphan.write_text(json.dumps({'kind': 'shiba-ufs-action-outcome-v1', 'plan_sha256': plan,
                                  'action': 'gate-read', 'outcome': {'exit': 0}}) + '\n')
    orphan.chmod(0o400)
    with journal.HostJournal.open(path, plan) as log:
        assert log.consumed('gate-read') and log.state('gate-read') == 'ambiguous'
        refused('orphan outcome still prevents repeat', lambda: log.consume('gate-read'), (FileExistsError,))
    assert not (path / 'gate-read.intent.json').exists()
    checks.append('orphan outcome never recreates a missing intent')

    with journal.HostJournal.open(path, plan) as log:
        moved = fixture_home / 'moved'
        path.rename(moved)
        path.mkdir(mode=0o700)
        log.consume('restore-readback')
        assert (moved / 'restore-readback.intent.json').is_file()
        assert not (path / 'restore-readback.intent.json').exists()
    checks.append('journal directory inode remains pinned after pathname replacement')

    with journal.HostJournal.open(moved, plan) as log:
        log.close()
        refused('closed journal refuses actions', lambda: log.consume('gate-read'))
    assert set(os.listdir('/proc/self/fd')) == before
    checks.append('rejection/reopen paths leave no FD leak')

print(json.dumps({'controls_passed': len(checks),
                  'scope': 'real private RAM filesystem/O_EXCL/FD ownership; no approval/phase authorization or target operation'}))
