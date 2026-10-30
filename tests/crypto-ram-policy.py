"""Exercise real file/stat boundaries; no block device or DM control is opened."""
from pathlib import Path
import argparse
import os
import shlex
import shutil
import subprocess
import tempfile

source = Path(__file__).resolve().parents[1] / 'tools/crypto-ram-policy.sh'
assert source.is_file(), 'RAM crypto backing-file policy is missing'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--busybox', type=Path)
args = parser.parse_args()
shell = [str(args.busybox), 'sh'] if args.busybox else [shutil.which('sh')]
bb = shlex.quote(str(args.busybox)) if args.busybox else 'command'

with tempfile.TemporaryDirectory(prefix='shiba-crypto-policy-', dir='/dev/shm') as temporary:
    root = Path(temporary)
    backing = root / 'backing.luks'
    with backing.open('xb') as output:
        output.truncate(64 * 1024 * 1024)
    backing.chmod(0o600)

    def allowed(path):
        script = f'bb() {{ {bb} "$@"; }}; . {shlex.quote(str(source))}; ramcrypto_backing_ok "$1"'
        return subprocess.run([*shell, '-c', script, 'policy', str(path)],
                              capture_output=True, text=True, timeout=5).returncode == 0

    assert allowed(backing), 'A private 64 MiB regular tmpfs file must be accepted'
    assert not allowed(root), 'A directory must be refused'
    assert not allowed(root / 'missing'), 'A missing file must be refused'
    link = root / 'link'; link.symlink_to(backing)
    assert not allowed(link), 'A symlink must be refused'
    hard = root / 'hard'; os.link(backing, hard)
    assert not allowed(backing), 'Multiple hard links must be refused'
    hard.unlink()
    with backing.open('r+b') as output:
        output.truncate(64 * 1024 * 1024 - 1)
    assert not allowed(backing), 'Wrong-sized backing must be refused'
    with backing.open('r+b') as output:
        output.truncate(64 * 1024 * 1024)
    backing.chmod(0o644)
    assert not allowed(backing), 'Non-private backing must be refused'
print('RAM crypto: seven real tmpfs file boundary checks passed; no mapping or mount')

with tempfile.TemporaryDirectory(prefix='shiba-loop-policy-', dir='/dev/shm') as temporary:
    root = Path(temporary)
    loop = root / 'loop0'; (loop / 'loop').mkdir(parents=True)
    fields = {'ro': '0', 'loop/backing_file': '/private/backing.luks',
              'loop/offset': '0', 'loop/sizelimit': '0', 'loop/autoclear': '0'}
    for key, value in fields.items(): (loop / key).write_text(value + '\n')

    def loop_ok():
        script = f'bb() {{ {bb} "$@"; }}; . {shlex.quote(str(source))}; ramcrypto_loop_metadata_ok "$1" "$2"'
        return subprocess.run([*shell, '-c', script, 'policy', '/private/backing.luks', str(loop)],
                              capture_output=True, text=True, timeout=5).returncode == 0

    assert loop_ok(), 'Exact loop backing and zero offset/limit must be accepted'
    for key, bad in [('ro', '1'), ('loop/backing_file', '/dev/sda'),
                     ('loop/offset', '4096'), ('loop/sizelimit', '4096'),
                     ('loop/autoclear', '1')]:
        (loop / key).write_text(bad + '\n')
        assert not loop_ok(), f'Unsafe loop metadata accepted: {key}'
        (loop / key).write_text(fields[key] + '\n')
print('RAM crypto: six modeled loop metadata checks passed; no device opened')

def policy(function, *values):
    script = f'bb() {{ {bb} "$@"; }}; . {shlex.quote(str(source))}; {function} "$@"'
    return subprocess.run([*shell, '-c', script, 'policy', *values],
                          capture_output=True, text=True, timeout=5).returncode == 0

assert policy('ramcrypto_status_ok', '0 98304 crypt', '98304')
assert policy('ramcrypto_status_ok', '0 98304 crypt  ', '98304')
for row, size in [('1 98304 crypt', '98304'), ('0 98304 linear', '98304'),
                  ('0 98304 crypt other', '98304'), ('0 98304 crypt\n0 98304 crypt', '98304'),
                  ('0 98304 crypt', '98305'), ('0 0 crypt', '0'),
                  ('0 131073 crypt', '131073'), ('0 098304 crypt', '098304'),
                  ('0 1+1 crypt', '1+1')]:
    assert not policy('ramcrypto_status_ok', row, size), (row, size)
print('RAM crypto: eleven crypt-target/range parser cases passed')

with tempfile.TemporaryDirectory(prefix='shiba-mount-policy-', dir='/dev/shm') as temporary:
    info = Path(temporary) / 'mountinfo'
    target = '/run/shiba-crypto-ram/mnt'
    good = f'77 60 253:0 / {target} rw,relatime - ext4 /dev/mapper/shiba-ram-crypto-80 rw\n'
    info.write_text(good)
    assert policy('ramcrypto_mount_metadata_ok', str(info), target, '253:0')
    for bad in [good.replace('253:0', '8:0'), good.replace(' - ext4 ', ' - xfs '),
                good.replace('rw,relatime', 'ro,relatime'), good.replace('/mnt ', '/elsewhere '),
                good.replace(' / /run', ' /subdir /run'), good + good, '']:
        info.write_text(bad)
        assert not policy('ramcrypto_mount_metadata_ok', str(info), target, '253:0'), bad
print('RAM crypto: eight modeled mount identity cases passed')

with tempfile.TemporaryDirectory(prefix='shiba-map-policy-', dir='/dev/shm') as temporary:
    root = Path(temporary); mapped = root / 'dm-0'; loop = root / 'loop0'; loop.mkdir()
    (mapped / 'dm').mkdir(parents=True); (mapped / 'slaves').mkdir()
    name = 'shiba-ram-crypto-80'
    fields = {'ro': '0', 'dm/name': name, 'dm/uuid': f'CRYPT-LUKS2-public-{name}'}
    for key, value in fields.items(): (mapped / key).write_text(value + '\n')
    (mapped / 'slaves/loop0').symlink_to(loop)
    assert policy('ramcrypto_map_metadata_ok', str(mapped), name, str(loop))
    for key, bad in [('ro', '1'), ('dm/name', 'unrelated'), ('dm/uuid', 'CRYPT-PLAIN-other')]:
        (mapped / key).write_text(bad + '\n')
        assert not policy('ramcrypto_map_metadata_ok', str(mapped), name, str(loop)), key
        (mapped / key).write_text(fields[key] + '\n')
    (mapped / 'slaves/sda').symlink_to(loop)
    assert not policy('ramcrypto_map_metadata_ok', str(mapped), name, str(loop))
    (mapped / 'slaves/sda').unlink(); (mapped / 'slaves/loop0').unlink()
    (mapped / 'slaves/loop0').symlink_to(root / 'unrelated-loop')
    assert not policy('ramcrypto_map_metadata_ok', str(mapped), name, str(loop))
print('RAM crypto: six modeled mapper graph cases passed')
