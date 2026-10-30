"""Native userspace preflight on private RAM files; no mapper, loop or mount."""
from pathlib import Path
import hashlib
import json
import os
import platform
import stat
import subprocess
import sys
import tempfile

assert platform.machine() == 'aarch64' and os.geteuid() != 0
assert os.getsid(0) == os.getpid() == os.getpgrp()
out = Path(sys.argv[1]).resolve(strict=True)
assert out.parent == Path('/nix/store') and out.is_dir()
os.umask(0o077)
commands = []


def run(name, arguments, *, data=None, expected=0):
    argv = [str(out/'bin'/name), *map(str,arguments)]
    r = subprocess.run(argv,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
    commands.append(dict(argv=argv,exit=r.returncode,stdout_bytes=len(r.stdout),stderr=r.stderr.decode(errors='replace')))
    assert r.returncode == expected, (name,r.returncode,r.stdout,r.stderr)
    return r.stdout


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


with tempfile.TemporaryDirectory(prefix='shiba-crypto-preflight-',dir='/dev/shm') as temporary:
    root = Path(temporary)
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    free = os.statvfs(root)
    assert free.f_bavail*free.f_frsize > 256*1024*1024
    luks = root/'volume.luks'
    fs = root/'filesystem.ext4'
    for path,size in [(luks,64*1024*1024),(fs,32*1024*1024)]:
        with path.open('xb') as stream:stream.truncate(size)
        assert path.is_file() and not path.is_symlink() and stat.S_ISREG(path.stat().st_mode)
    # Public disposable fixture values, passed on stdin; never a user key.
    password = b'SHIBA-PUBLIC-REGULAR-FILE-FIXTURE\n'
    run('cryptsetup',['luksFormat','--type','luks2','--batch-mode','--disable-locks',
                     '--cipher','aes-xts-plain64','--key-size','512',
                     '--pbkdf','argon2id','--pbkdf-memory','32768','--pbkdf-parallel','1',
                     '--pbkdf-force-iterations','4','--key-file','-',luks],data=password)
    metadata = json.loads(run('cryptsetup',['luksDump','--dump-json-metadata',luks]))
    assert metadata['keyslots']['0']['kdf']['type'] == 'argon2id'
    assert metadata['segments']['0']['type'] == 'crypt'
    before = digest(luks)
    run('cryptsetup',['open','--test-passphrase','--batch-mode','--disable-locks','--key-file','-',luks],data=password)
    run('cryptsetup',['open','--test-passphrase','--batch-mode','--disable-locks','--key-file','-',luks],
        data=b'SHIBA-PUBLIC-WRONG-FIXTURE\n',expected=2)
    assert digest(luks) == before, 'Password checks changed the regular-file volume'
    seed = root/'seed';seed.mkdir()
    payload = b'SHIBA-EXT4-PUBLIC-FIXTURE\n'*8192
    (seed/'proof.txt').write_bytes(payload)
    run('mke2fs',['-q','-t','ext4','-F','-b','4096','-m','0',
                 '-E','lazy_itable_init=0,lazy_journal_init=0','-L','shiba-ram','-U',
                 'd1272540-e08b-4c1e-b390-59b2c60f8d77','-d',seed,fs])
    with fs.open('rb') as stream:os.fsync(stream.fileno())
    fs_before = digest(fs)
    run('e2fsck',['-f','-n',fs])
    recovered = run('debugfs',['-R','cat /proof.txt',fs])
    assert recovered == payload and digest(fs) == fs_before
    result = dict(accepted=True,system=platform.machine(),unprivileged=True,
                  payload=str(out),luks_metadata_kdf='argon2id',
                  correct_passphrase_accepted=True,wrong_passphrase_rejected=True,
                  passphrase_checks_read_only=True,ext4_metadata_check=True,
                  ext4_payload_sha256=hashlib.sha256(recovered).hexdigest(),
                  commands=commands,
                  scope='native compact userspace on separate regular RAM files; no dm-crypt payload I/O, loop, mount, phone or UFS proof')
print(json.dumps(result,indent=2))
