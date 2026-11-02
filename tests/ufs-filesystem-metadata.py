"""Exercise real file/stat boundaries; no block device or DM control is opened."""
from pathlib import Path
import argparse
import os
import shlex
import shutil
import subprocess
import tempfile

source = Path(__file__).resolve().parents[1] / 'tools/ufs-filesystem-policy.sh'
assert source.is_file(), 'Physical filesystem metadata policy is missing'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--busybox', type=Path)
args = parser.parse_args()
shell = [str(args.busybox), 'sh'] if args.busybox else [shutil.which('sh')]
bb = shlex.quote(str(args.busybox)) if args.busybox else 'command'

def policy(function, *values, failed_command='', failed_path=''):
    script = f'''bb() {{
    {bb} "$@"; rc=$?
    if [ "$1" = {shlex.quote(failed_command)} ]; then
        for arg in "$@"; do [ "$arg" != {shlex.quote(failed_path)} ] || return 37; done
    fi
    return "$rc"
}}; . {shlex.quote(str(source))}; {function} "$@"'''
    return subprocess.run([*shell, '-c', script, 'policy', *values],
                          capture_output=True, text=True, timeout=5).returncode == 0

assert policy('fscrypto_status_ok', '0 98304 crypt', '98304')
assert policy('fscrypto_status_ok', '0 98304 crypt  ', '98304')
for row, size in [('1 98304 crypt', '98304'), ('0 98304 linear', '98304'),
                  ('0 98304 crypt other', '98304'), ('0 98304 crypt\n0 98304 crypt', '98304'),
                  ('0 98304 crypt', '98305'), ('0 0 crypt', '0'),
                  ('0 131073 crypt', '131073'), ('0 098304 crypt', '098304'),
                  ('0 1+1 crypt', '1+1')]:
    assert not policy('fscrypto_status_ok', row, size), (row, size)
print('Physical filesystem: eleven crypt-target/range parser cases passed')

with tempfile.TemporaryDirectory(prefix='shiba-mount-policy-', dir='/dev/shm') as temporary:
    info = Path(temporary) / 'mountinfo'
    target = '/run/shiba-crypto-ram/mnt'
    good = f'77 60 253:0 / {target} rw,relatime - ext4 /dev/mapper/shiba-ufs-filesystem-v1 rw\n'
    info.write_text(good)
    assert policy('fscrypto_mount_metadata_ok', str(info), target, '253:0')
    for bad in [good.replace('253:0', '8:0'), good.replace(' - ext4 ', ' - xfs '),
                good.replace('rw,relatime', 'ro,relatime'), good.replace('/mnt ', '/elsewhere '),
                good.replace(' / /run', ' /subdir /run'), good + good, '']:
        info.write_text(bad)
        assert not policy('fscrypto_mount_metadata_ok', str(info), target, '253:0'), bad
print('Physical filesystem: eight modeled mount identity cases passed')

with tempfile.TemporaryDirectory(prefix='shiba-map-policy-', dir='/dev/shm') as temporary:
    root = Path(temporary); mapped = root / 'dm-0'; loop = root / 'sda13'; loop.mkdir()
    (mapped / 'dm').mkdir(parents=True); (mapped / 'slaves').mkdir()
    name = 'shiba-ufs-filesystem-v1'
    fields = {'ro': '0', 'dm/name': name, 'dm/uuid': f'CRYPT-LUKS2-public-{name}'}
    for key, value in fields.items(): (mapped / key).write_text(value + '\n')
    (mapped / 'slaves/sda13').symlink_to(loop)
    assert policy('fscrypto_map_metadata_ok', str(mapped), name, str(loop))
    for command, path in [('cat', mapped/'ro'), ('cat', mapped/'dm/name'),
                          ('cat', mapped/'dm/uuid'), ('readlink', mapped/'slaves/sda13')]:
        assert not policy('fscrypto_map_metadata_ok', str(mapped), name, str(loop),
                          failed_command=command, failed_path=str(path)), ('failed mapper read accepted', path)
    for key, bad in [('ro', '1'), ('dm/name', 'unrelated'), ('dm/uuid', 'CRYPT-PLAIN-other')]:
        (mapped / key).write_text(bad + '\n')
        assert not policy('fscrypto_map_metadata_ok', str(mapped), name, str(loop)), key
        (mapped / key).write_text(fields[key] + '\n')
    (mapped / 'slaves/sda').symlink_to(loop)
    assert not policy('fscrypto_map_metadata_ok', str(mapped), name, str(loop))
    (mapped / 'slaves/sda').unlink(); (mapped / 'slaves/sda13').unlink()
    (mapped / 'slaves/sda13').symlink_to(root / 'unrelated-partition')
    assert not policy('fscrypto_map_metadata_ok', str(mapped), name, str(loop))
print('Physical filesystem: six modeled mapper graph cases passed')

with tempfile.TemporaryDirectory(prefix='shiba-fs-target-', dir='/dev/shm') as tmp:
    disk = Path(tmp) / 'sda'; part = disk / 'sda13'; part.mkdir(parents=True)
    (disk / 'queue').mkdir()
    fields = {'ro':'0','size':'499490816','dev':'8:0',
              'queue/logical_block_size':'4096','queue/physical_block_size':'4096'}
    for key,value in fields.items(): (disk/key).write_text(value+'\n')
    part_fields = {'ro':'0','size':'131072','start':'1227824','partition':'13','dev':'8:13','uevent':'PARTNAME=boot_a'}
    for key,value in part_fields.items(): (part/key).write_text(value+'\n')
    assert policy('fscrypto_target_metadata_ok',str(part),str(disk))
    for command, path in [('readlink', part), ('readlink', disk),
                          *[('cat', disk/key) for key in fields],
                          *[('cat', part/key) for key in part_fields]]:
        assert not policy('fscrypto_target_metadata_ok', str(part), str(disk),
                          failed_command=command, failed_path=str(path)), ('failed target read accepted', path)
    for base,key,bad in [(disk,'ro','1'),(disk,'size','499490815'),(disk,'dev','8:16'),
                         (disk,'queue/logical_block_size','512'),(disk,'queue/physical_block_size','512'),
                         (part,'ro','1'),(part,'size','131064'),(part,'start','1227832'),
                         (part,'partition','14'),(part,'dev','8:14'),(part,'uevent','PARTNAME=boot_b'),
                         (part,'uevent','PARTNAME=boot_a\nPARTNAME=boot_a')]:
        original=(base/key).read_text();(base/key).write_text(bad+'\n')
        assert not policy('fscrypto_target_metadata_ok',str(part),str(disk)),(key,bad)
        (base/key).write_text(original)
    assert not policy('fscrypto_target_metadata_ok',str(part),str(disk.parent))
print('Physical filesystem: fourteen modeled fixed-target geometry checks passed')

with tempfile.TemporaryDirectory(prefix='shiba-fs-ram-image-', dir='/dev/shm') as tmp:
    image=Path(tmp)/'image'
    image.touch(mode=0o600)
    with image.open('r+b') as stream: stream.truncate(67108864)
    assert policy('fscrypto_image_file_ok', str(image))
    for command, path in [('stat', str(image)), ('id', '-u')]:
        assert not policy('fscrypto_image_file_ok', str(image), failed_command=command,
                          failed_path=path), ('failed image metadata read accepted', command)
print('Physical filesystem: nineteen failed-command/valid-output regressions passed')
