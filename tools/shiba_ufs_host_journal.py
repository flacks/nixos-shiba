"""Durable one-use bookkeeping, without phase authorization or target actions.

The frozen orchestrator must enforce approval, context and phase prerequisites.
Intent files are never erased or reused, including incomplete writes. Outcomes
record observations; their existence does not imply success or retirement.
"""
from pathlib import Path
from contextlib import contextmanager
import errno
import fcntl
import json
import os
import stat
import threading

from shiba_ufs_filesystem_host import _record, _require, _sha

ACTIONS = frozenset((
    'gate-entry', 'gate-boot', 'gate-read', 'filesystem-boot', 'filesystem-observe',
    'restore-boot', 'restore-reopen', 'restore-upload', 'restore-observe', 'restore-readback',
    'rescue-boot', 'rescue-upload', 'rescue-observe', 'rescue-readback',
    'return-b-entry', 'return-b-start', 'android-final',
    'fallback-flash', 'interval-violation',
))


class HostJournal:
    def __init__(self, directory_fd, plan_sha256):
        self._fd = directory_fd
        self._plan = plan_sha256
        self._lock = threading.Lock()

    @classmethod
    def create(cls, path, plan_sha256):
        _require(_sha(plan_sha256), 'Invalid plan digest')
        path = Path(path)
        path.mkdir(mode=0o700)  # Existing runs never reset their counters.
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        result = cls(fd, plan_sha256)
        try:
            os.fchmod(fd, 0o700)
            parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
            # A visible valid anchor permits reopening. Publish it only after
            # the new directory entry itself passed its parent durability gate.
            result._write('anchor.json', {'kind': 'shiba-ufs-journal-v1', 'plan_sha256': plan_sha256})
            return result
        except BaseException:
            result.close()
            raise

    @classmethod
    def open(cls, path, plan_sha256):
        _require(_sha(plan_sha256), 'Invalid plan digest')
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        result = cls(fd, plan_sha256)
        try:
            result._anchor()
            return result
        except BaseException:
            result.close()
            raise

    def close(self):
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)

    def __enter__(self):
        self._directory()
        return self

    def __exit__(self, *unused):
        self.close()

    @property
    def plan_sha256(self):
        self._anchor()
        return self._plan

    @contextmanager
    def exclusive(self):
        """Serialize a complete phase through its outcome, without waiting."""
        if not self._lock.acquire(blocking=False):
            raise BlockingIOError(errno.EWOULDBLOCK, 'Journal operation is active')
        try:
            self._anchor()
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                yield
            finally:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            self._lock.release()

    def _directory(self):
        _require(self._fd is not None, 'Journal is closed')
        info = os.fstat(self._fd)
        _require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and
                 stat.S_IMODE(info.st_mode) == 0o700, 'Journal directory metadata changed')

    def _action(self, action):
        _require(type(action) is str and action in ACTIONS, 'Unknown journal action')
        self._anchor()

    def _exists(self, name):
        try:
            os.stat(name, dir_fd=self._fd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        return True

    def _write(self, name, value):
        self._directory()
        data = (json.dumps(value, separators=(',', ':'), sort_keys=True, allow_nan=False) + '\n').encode('ascii')
        _require(2 <= len(data) <= 4096, 'Journal record is oversized')
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600, dir_fd=self._fd)
        try:
            remaining = memoryview(data)
            while remaining:
                count = os.write(fd, remaining)
                _require(count > 0, 'Short journal write')
                remaining = remaining[count:]
            os.fchmod(fd, 0o400)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(self._fd)

    def _read(self, name):
        self._directory()
        metadata = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=self._fd)
        source = None
        try:
            initial = os.fstat(metadata)
            _require(stat.S_ISREG(initial.st_mode) and initial.st_uid == os.getuid() and
                     stat.S_IMODE(initial.st_mode) == 0o400 and initial.st_nlink == 1 and
                     2 <= initial.st_size <= 4096, 'Invalid journal record metadata')
            source = os.open('/proc/self/fd/' + str(metadata), os.O_RDONLY | os.O_CLOEXEC)
            data = bytearray()
            while len(data) <= 4096:
                block = os.read(source, min(4097 - len(data), 4096))
                if not block:
                    break
                data.extend(block)
            final = os.fstat(source)
            _require(len(data) == initial.st_size, 'Journal record changed')
            for field in ('st_dev', 'st_ino', 'st_uid', 'st_mode', 'st_nlink', 'st_size', 'st_mtime_ns'):
                _require(getattr(initial, field) == getattr(final, field), 'Journal inode changed')
            return _record(bytes(data))
        finally:
            if source is not None:
                os.close(source)
            os.close(metadata)

    def _anchor(self):
        value = self._read('anchor.json')
        _require(value == {'kind': 'shiba-ufs-journal-v1', 'plan_sha256': self._plan}, 'Journal plan changed')

    def _intent(self, action):
        value = self._read(action + '.intent.json')
        expected = {'kind': 'shiba-ufs-action-intent-v1', 'plan_sha256': self._plan, 'action': action}
        _require(set(value) in (set(expected), set(expected) | {'context'}) and
                 all(value[key] == item for key, item in expected.items()), 'Invalid intent envelope')
        if 'context' in value:
            _require(type(value['context']) is dict, 'Intent context must be an object')
        return value

    def _outcome(self, action):
        value = self._read(action + '.outcome.json')
        _require(set(value) == {'kind', 'plan_sha256', 'action', 'outcome'} and
                 value['kind'] == 'shiba-ufs-action-outcome-v1' and value['plan_sha256'] == self._plan and
                 value['action'] == action and type(value['outcome']) is dict, 'Invalid outcome envelope')
        return value['outcome']

    def consume(self, action, *, context=None):
        self._action(action)
        if self._exists(action + '.outcome.json'):
            raise FileExistsError(errno.EEXIST, 'Action already has an outcome', action)
        value = {'kind': 'shiba-ufs-action-intent-v1', 'plan_sha256': self._plan, 'action': action}
        if context is not None:
            _require(type(context) is dict, 'Intent context must be an object')
            value['context'] = context
        self._write(action + '.intent.json', value)

    def context(self, action):
        self._action(action)
        if not self._exists(action + '.intent.json'):
            return None
        return self._intent(action).get('context')

    def consumed(self, action):
        self._action(action)
        # Presence consumes even a partial or malformed marker. Never open a
        # special marker for data merely to decide whether an action may repeat.
        return self._exists(action + '.intent.json') or self._exists(action + '.outcome.json')

    def record_outcome(self, action, outcome):
        self._action(action)
        self._intent(action)
        _require(type(outcome) is dict, 'Outcome must be an object')
        self._write(action + '.outcome.json', {'kind': 'shiba-ufs-action-outcome-v1',
                    'plan_sha256': self._plan, 'action': action, 'outcome': outcome})

    def state(self, action):
        self._action(action)
        if not self._exists(action + '.intent.json'):
            return 'ambiguous' if self._exists(action + '.outcome.json') else 'new'
        try:
            self._intent(action)
            if self._exists(action + '.outcome.json'):
                self._outcome(action)
                return 'observed'
        except (ValueError, OSError):
            return 'ambiguous'
        return 'reserved'

    def outcome(self, action):
        state = self.state(action)
        _require(state != 'ambiguous', 'Journal outcome is ambiguous')
        return self._outcome(action) if state == 'observed' else None
