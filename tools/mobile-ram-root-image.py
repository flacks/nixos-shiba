"""Create one disposable LUKS2 root from a frozen public Nix-store filesystem.

Only a newly created private RAM file is formatted. No block target is accepted.
The private output retains a disposable test credential for the later RAM boot.
"""
from pathlib import Path
import argparse
import fcntl
import hashlib
import json
import os
import re
import resource
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid


OFFSET = 16 * 1024**2
MAXIMUM = 2 * 1024**3
CHUNK = 1024**2


def digest_fd(fd, length, tick=lambda: None):
    digest = hashlib.sha256()
    position = 0
    while position < length:
        tick()
        data = os.pread(fd, min(CHUNK, length - position), position)
        if not data:
            raise RuntimeError('Unexpected EOF while hashing the owned extent')
        digest.update(data)
        position += len(data)
    return digest.hexdigest()


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class Builder:
    def __init__(self, args):
        self.args = args
        self.uid = int(os.environ.get('SUDO_UID', os.getuid()))
        self.gid = int(os.environ.get('SUDO_GID', os.getgid()))
        self.output = args.output.absolute()
        self.tools = {name: str(Path(shutil.which(name)).resolve(strict=True))
                      for name in ['cryptsetup', 'losetup', 'findmnt', 'e2fsck']}
        self.key = None
        self.ram = None
        self.parent_fd = None
        self.output_fd = None
        self.manifest_created = False
        self.published = {}
        self.reserved = False
        self.readonly = False
        self.deadline = time.monotonic() + args.seconds
        self.cleanup_deadline = None
        self.close_attempted = False
        self.data = dict(phase='preflight', format_admitted=False, open_admissions=0,
                         close_admissions=0, generation=args.generation,
                         plaintext_sha256=args.sha256, mapping_retired=False, loops_retired=False)

    def save(self, phase, **values):
        self.data.update(phase=phase, **values)
        initial = not self.manifest_created
        name = 'manifest.json' if initial else '.record-' + secrets.token_hex(16)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=self.output_fd)
        if initial:
            self.manifest_created = True
        try:
            with os.fdopen(fd, 'w') as out:
                json.dump(self.data, out, indent=2)
                out.write('\n')
                out.flush()
                os.fchown(out.fileno(), self.uid, self.gid)
                os.fsync(out.fileno())
            if not initial:
                os.replace(name, 'manifest.json', src_dir_fd=self.output_fd, dst_dir_fd=self.output_fd)
            os.fsync(self.output_fd)
        finally:
            if not initial:
                try:
                    os.unlink(name, dir_fd=self.output_fd)
                except FileNotFoundError:
                    pass

    def budget(self):
        deadline = self.cleanup_deadline if self.cleanup_deadline is not None else self.deadline
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError('Owned image operation deadline expired')
        return min(60, remaining)

    def confirm_output_name(self):
        parent = self.output.parent.lstat()
        current = os.stat(self.output.name, dir_fd=self.parent_fd, follow_symlinks=False)
        if (not stat.S_ISDIR(parent.st_mode) or not stat.S_ISDIR(current.st_mode)
                or (parent.st_dev, parent.st_ino) != self.parent_identity
                or (current.st_dev, current.st_ino) != self.output_identity
                or current.st_uid != self.uid or stat.S_IMODE(current.st_mode) != 0o700):
            raise RuntimeError('Reserved output directory pathname changed')
        for name, expected in self.published.items():
            info = os.stat(name, dir_fd=self.output_fd, follow_symlinks=False)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != self.uid or info.st_nlink != 1
                    or stat.S_IMODE(info.st_mode) != 0o400
                    or (info.st_dev, info.st_ino, info.st_size) != expected):
                raise RuntimeError('Published file identity changed')

    def reserve_output(self):
        self.parent_fd = os.open(self.output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        parent = os.fstat(self.parent_fd)
        if parent.st_uid != self.uid or stat.S_IMODE(parent.st_mode) != 0o700:
            raise RuntimeError('Opened output parent differs from private operator boundary')
        self.parent_identity = (parent.st_dev, parent.st_ino)
        child = os.fork()
        if child == 0:
            try:
                os.setgroups([])
                os.setgid(self.gid)
                os.setuid(self.uid)
                os.mkdir(self.output.name, mode=0o700, dir_fd=self.parent_fd)
                os._exit(0)
            except BaseException:
                os._exit(1)
        result, status = os.waitpid(child, 0)
        if result != child or os.waitstatus_to_exitcode(status) != 0:
            raise RuntimeError('Operator could not reserve a new output directory')
        self.output_fd = os.open(self.output.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                                 dir_fd=self.parent_fd)
        current = os.fstat(self.output_fd)
        if (current.st_uid != self.uid or stat.S_IMODE(current.st_mode) != 0o700
                or os.listdir(self.output_fd)):
            raise RuntimeError('Output must be an empty operator-owned private directory')
        self.output_identity = (current.st_dev, current.st_ino)
        lease = os.open('.transaction', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o400, dir_fd=self.output_fd)
        try:
            os.fchown(lease, self.uid, self.gid)
            os.fsync(lease)
        finally:
            os.close(lease)
        self.reserved = True
        os.fsync(self.parent_fd)
        os.fsync(self.output_fd)
        self.confirm_output_name()

    def run(self, program, *arguments, key=False):
        if key:
            os.lseek(self.key, 0, os.SEEK_SET)
        result = subprocess.run([self.tools[program], *map(str, arguments)],
                                pass_fds=(self.key,) if key else (), stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=self.budget())
        if result.returncode:
            raise RuntimeError(program + ' failed: ' + result.stderr[-2048:])
        return result.stdout

    def crypt(self, *arguments):
        return self.run('cryptsetup', *arguments,
                        '--key-file', '/proc/self/fd/' + str(self.key), key=True)

    def associated_loops(self):
        result = self.run('losetup', '--json', '--list', '--associated', self.image,
                          '--output', 'NAME,BACK-FILE,OFFSET,SIZELIMIT,AUTOCLEAR')
        return json.loads(result).get('loopdevices') or []

    def confirm_mapping(self, readonly):
        info = os.stat(self.mapper)
        if not stat.S_ISBLK(info.st_mode):
            raise RuntimeError('Owned mapper is not a block device')
        dm = Path('/sys/dev/block') / f'{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}' / 'dm/uuid'
        expected = 'CRYPT-LUKS2-' + self.volume_uuid.replace('-', '') + '-' + self.name
        if dm.read_text().strip() != expected:
            raise RuntimeError('Mapper UUID does not identify this transaction')
        status = self.run('cryptsetup', 'status', self.name)
        device = re.search(r'^\s*device:\s*(/dev/loop[0-9]+)\s*$', status, re.MULTILINE)
        mode = re.search(r'^\s*mode:\s*(.+?)\s*$', status, re.MULTILINE)
        loops = self.associated_loops()
        if not device or not mode or len(loops) != 1 or loops[0]['name'] != device[1]:
            raise RuntimeError('Mapping does not use the one owned loop')
        loop = loops[0]
        backing = os.stat(loop['back-file'])
        if ((backing.st_dev, backing.st_ino) != self.backing or int(loop['offset']) != 0
                or int(loop['sizelimit']) != 0 or loop['autoclear'] not in (True, 1)):
            raise RuntimeError('Loop backing identity or lifetime differs')
        if mode[1] != ('readonly' if readonly else 'read/write'):
            raise RuntimeError('Unexpected mapping access mode')

    def open_mapping(self, readonly=False):
        if self.mapper.exists() or self.mapper.is_symlink():
            raise RuntimeError('Mapper name already exists')
        self.close_attempted = False
        self.readonly = readonly
        self.save('open-admitted', open_admissions=self.data['open_admissions'] + 1,
                  mapping_retired=False, loops_retired=False)
        arguments = ['open', '--type', 'luks2'] + (['--readonly'] if readonly else [])
        self.crypt(*arguments, self.image, self.name)
        self.confirm_mapping(readonly)

    def close_mapping(self):
        self.close_attempted = True
        self.save('close-admitted', close_admissions=self.data['close_admissions'] + 1)
        self.run('cryptsetup', 'close', self.name)
        deadline = time.monotonic() + 5
        while self.mapper.exists() or self.mapper.is_symlink() or self.associated_loops():
            if time.monotonic() >= deadline:
                raise RuntimeError('Owned mapping/loop retirement not confirmed')
            time.sleep(0.05)
        self.save('retired', mapping_retired=True, loops_retired=True)

    def publish_file(self, name, source_fd, length, expected_sha256=None):
        fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o400, dir_fd=self.output_fd)
        try:
            position = 0
            while position < length:
                self.budget()
                data = os.pread(source_fd, min(CHUNK, length - position), position)
                if not data:
                    raise RuntimeError('Unexpected EOF while publishing the owned file')
                while data:
                    written = os.write(fd, data)
                    if not written:
                        raise RuntimeError('Output write made no progress')
                    data = data[written:]
                    position += written
            os.fsync(fd)
            if expected_sha256 is not None and digest_fd(fd, length, self.budget) != expected_sha256:
                raise RuntimeError('Published ciphertext copy differs')
            os.fchown(fd, self.uid, self.gid)
            os.fchmod(fd, 0o400)
            os.fsync(fd)
            info = os.fstat(fd)
            if info.st_nlink != 1 or info.st_size != length:
                raise RuntimeError('Published file has unexpected aliases or size')
            self.published[name] = (info.st_dev, info.st_ino, info.st_size)
        finally:
            os.close(fd)

    def build(self):
        source = self.args.source.resolve(strict=True)
        if os.geteuid() != 0 or not str(source).startswith('/nix/store/'):
            raise RuntimeError('Run as root with a public frozen Nix-store filesystem')
        if not re.fullmatch(r'[0-9a-f]{64}', self.args.sha256):
            raise RuntimeError('Expected source SHA256 required')
        if not re.fullmatch(r'/nix/store/[0-9a-z]{32}-nixos-system-[A-Za-z0-9+._-]+', self.args.generation):
            raise RuntimeError('Expected system generation required')
        if not 1 <= self.args.seconds <= 300:
            raise RuntimeError('Operation budget must be 1-300 seconds')
        parent = self.output.parent.resolve(strict=True)
        owner = parent.stat()
        if parent != self.output.parent or owner.st_uid != self.uid or stat.S_IMODE(owner.st_mode) != 0o700:
            raise RuntimeError('Output parent must be an operator-owned private directory')
        before = source.lstat()
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != 0 or before.st_mode & 0o222
                or not 32 * 1024**2 <= before.st_size <= MAXIMUM - OFFSET or before.st_size % 4096):
            raise RuntimeError('Invalid frozen filesystem source')
        source_fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            if identity(os.fstat(source_fd)) != identity(before) or digest_fd(source_fd, before.st_size, self.budget) != self.args.sha256:
                raise RuntimeError('Frozen filesystem identity/hash mismatch')
            self.run('e2fsck', '-f', '-n', source)
            self.reserve_output()
            current = os.fstat(self.output_fd)
            self.save('prepared', source=str(source), source_bytes=before.st_size,
                      tools=self.tools, output_device=current.st_dev, output_inode=current.st_ino,
                      credential='Disposable test key, private output/test-key; never Git/Nix/logs')
            self.ram = Path(tempfile.mkdtemp(prefix='shiba-root-image-', dir='/dev/shm'))
            if self.run('findmnt', '-n', '-o', 'FSTYPE', '--target', self.ram).strip() != 'tmpfs':
                raise RuntimeError('Private backing directory is not on tmpfs')
            self.image = self.ram / 'root.luks'
            total = before.st_size + OFFSET
            free = os.statvfs(self.ram)
            if free.f_bavail * free.f_frsize < total + 64 * 1024**2:
                raise RuntimeError('Insufficient host RAM-filesystem capacity')
            fd = os.open(self.image, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                os.posix_fallocate(fd, 0, total)
                self.backing = (os.fstat(fd).st_dev, os.fstat(fd).st_ino)
            finally:
                os.close(fd)
            self.key = os.memfd_create('shiba-disposable-key', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
            value = secrets.token_hex(32).encode()
            if os.write(self.key, value) != 64:
                raise RuntimeError('Incomplete disposable credential')
            del value
            seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
            fcntl.fcntl(self.key, fcntl.F_ADD_SEALS, seals)
            self.volume_uuid = str(uuid.uuid4())
            self.name = 'shiba-ram-' + uuid.uuid4().hex
            self.mapper = Path('/dev/mapper') / self.name
            if self.mapper.exists() or self.mapper.is_symlink():
                raise RuntimeError('Exclusive mapping name unavailable')
            self.save('format-admitted', format_admitted=True, ram_directory=str(self.ram),
                      mapping=self.name, luks_uuid=self.volume_uuid, ciphertext_bytes=total)
            self.crypt('luksFormat', '--batch-mode', '--type', 'luks2', '--cipher', 'aes-xts-plain64',
                       '--key-size', '512', '--sector-size', '512', '--offset', str(OFFSET // 512),
                       '--pbkdf', 'argon2id', '--pbkdf-memory', '65536', '--pbkdf-parallel', '1',
                       '--pbkdf-force-iterations', '4', '--uuid', self.volume_uuid, self.image)
            metadata = json.loads(self.run('cryptsetup', 'luksDump', '--dump-json-metadata', self.image))
            segment = metadata['segments']['0']
            if (int(segment['offset']) != OFFSET or int(segment['sector_size']) != 512
                    or segment['encryption'] != 'aes-xts-plain64'):
                raise RuntimeError('Unexpected actual LUKS2 data geometry')
            self.save('formatted', actual_data_offset=OFFSET, actual_sector_size=512)
            self.open_mapping()
            mapped = os.open(self.mapper, os.O_RDWR | os.O_CLOEXEC)
            try:
                position = 0
                while position < before.st_size:
                    self.budget()
                    data = os.pread(source_fd, min(CHUNK, before.st_size - position), position)
                    if not data:
                        raise RuntimeError('Source ended during filesystem copy')
                    while data:
                        written = os.pwrite(mapped, data, position)
                        if not written:
                            raise RuntimeError('Mapping write made no progress')
                        data = data[written:]
                        position += written
                os.fsync(mapped)
            finally:
                os.close(mapped)
            self.close_mapping()
            self.open_mapping(readonly=True)
            mapped = os.open(self.mapper, os.O_RDONLY | os.O_CLOEXEC)
            try:
                if digest_fd(mapped, before.st_size, self.budget) != self.args.sha256:
                    raise RuntimeError('Independent decrypted filesystem hash differs')
            finally:
                os.close(mapped)
            self.run('e2fsck', '-f', '-n', self.mapper)
            self.close_mapping()
            if identity(os.fstat(source_fd)) != identity(before):
                raise RuntimeError('Source identity changed during construction')
            self.image.chmod(0o400)
            fd = os.open(self.image, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
            try:
                ciphertext_hash = digest_fd(fd, total, self.budget)
                self.publish_file('root.luks', fd, total, expected_sha256=ciphertext_hash)
            finally:
                os.close(fd)
            self.publish_file('test-key', self.key, 64)
            shutil.rmtree(self.ram)
            self.ram = None
            self.save('complete', ciphertext_sha256=ciphertext_hash, fsck_exit=0,
                      mapping_retired=True, loops_retired=True, ram_directory_retired=True)
            os.fsync(self.output_fd)
            self.confirm_output_name()
            return self.data
        except BaseException as error:
            # Every helper is a synchronous, specifically reaped subprocess.
            # Never retry a failed close; retain the private RAM backing on error.
            if self.reserved:
                self.cleanup_deadline = time.monotonic() + 20
                cleanup_error = None
                if hasattr(self, 'mapper') and self.mapper.exists() and not self.close_attempted:
                    try:
                        self.confirm_mapping(self.readonly)
                        self.close_mapping()
                    except BaseException as cleanup:
                        cleanup_error = type(cleanup).__name__ + ': ' + str(cleanup)[:1024]
                self.save('failed', error=type(error).__name__ + ': ' + str(error)[:2048],
                          cleanup_error=cleanup_error, retained_ram=str(self.ram) if self.ram else None,
                          retained_output=os.readlink('/proc/self/fd/' + str(self.output_fd)))
            raise
        finally:
            os.close(source_fd)
            if self.key is not None:
                os.close(self.key)
            if self.output_fd is not None:
                os.close(self.output_fd)
            if self.parent_fd is not None:
                os.close(self.parent_fd)


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--generation', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--seconds', type=int, default=300)
    args = parser.parse_args()
    result = Builder(args).build()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(type(error).__name__ + ': ' + str(error), file=sys.stderr)
        raise SystemExit(1)
