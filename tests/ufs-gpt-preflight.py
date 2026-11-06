"""Run the real preflight with disposable sysfs/proc files and modeled device nodes."""

import argparse
import gzip
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--busybox', required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
source_path = root / 'tools/ufs-gpt-preflight.sh'
assert source_path.exists(), 'The GPT idle/configuration preflight is missing'
source = source_path.read_text()
cases = ('valid', 'writable', 'holder', 'duplicate-label', 'wrong-start', 'wrong-size',
         'wrong-disk-size', 'wrong-lbs', 'wrong-pbs', 'missing-partition', 'wrong-controller',
         'wrong-driver', 'wrong-lun', 'wrong-devt', 'mounted', 'empty-mounts', 'swap',
         'missing-swaps', 'bad-swap-header', 'missing-config', 'missing-gpt', 'duplicate-gpt',
         'wrong-profile', 'wrong-ro-profile', 'raw-prefix', 'restore-profile', 'root-profile',
         'late', 'wrong-trial', 'wrong-release', 'swap-disabled', 'swap-disabled-present',
         'failed-uname', 'failed-stat', 'failed-of-node', 'failed-driver', 'failed-zcat')
for case in cases:
    with tempfile.TemporaryDirectory(prefix='shiba-gpt-preflight-', dir='/dev/shm') as temporary:
        home = Path(temporary)
        sysfs, proc, dev, ram = [home / name for name in ('sys', 'proc', 'dev', 'run')]
        blocks = sysfs / 'class/block'
        controller = home / 'controller'
        node = sysfs / 'firmware/devicetree/base/shiba-ufs-handoff/ufs@13200000'
        driver = sysfs / 'bus/platform/drivers/exynos-ufshc'
        for path in (blocks, controller, node, driver, proc, dev, ram):
            path.mkdir(parents=True, exist_ok=True)
        (controller / 'of_node').symlink_to(node)
        (controller / 'driver').symlink_to(driver)
        for lun, name in enumerate(('sda', 'sdb', 'sdc', 'sdd')):
            hctl = controller / f'host0/target0:0:0/0:0:0:{lun}'
            disk = hctl / 'block' / name
            (disk / 'queue').mkdir(parents=True)
            (disk / 'holders').mkdir()
            (disk / 'device').symlink_to(hctl)
            for key, value in {'ro':'1', 'size':'499490816' if not lun else '65536',
                               'dev':f'8:{lun*16}', 'queue/logical_block_size':'4096',
                               'queue/physical_block_size':'4096'}.items():
                (disk / key).write_text(value + '\n')
            (blocks / name).symlink_to(disk)
        disk = (blocks / 'sda').resolve()
        inventory=json.loads((root/'tests/fixtures/shiba-storage-256gb.json').read_bytes())['inventory']
        for item in inventory['blocks']:
            name=item['name']
            if len(name)<=3: continue
            number=int(name[3:])
            part = (blocks/name[:3]).resolve() / name
            (part / 'holders').mkdir(parents=True)
            fields = {'ro':'1', 'partition':str(number), 'start':str(item['start512']),
                      'size':str(item['size512']), 'uevent':'PARTNAME='+item['partname']}
            for key, value in fields.items(): (part / key).write_text(value + '\n')
            (blocks / name).symlink_to(part)
        target = disk / 'sda34'
        (dev / 'sda').touch()
        (proc / 'uptime').write_text('301.0 0\n' if case=='late' else '20.0 0\n')
        (proc / 'mounts').write_text('rootfs / rootfs rw 0 0\nproc /proc proc rw 0 0\n')
        (proc / 'swaps').write_text('Filename Type Size Used Priority\n')
        config = 'CONFIG_SHIBA_UFS_GPT_TEST=y\nCONFIG_SHIBA_UFS_READ_ONLY=y\nCONFIG_SHIBA_UFS_HANDOFF=y\nCONFIG_SWAP=y\n'
        changes = {
            'writable':(disk/'ro','0\n'), 'wrong-start':(target/'start','19599153\n'),
            'wrong-size':(target/'size','67108864\n'), 'wrong-disk-size':(disk/'size','1000\n'),
            'wrong-lbs':(disk/'queue/logical_block_size','512\n'),
            'wrong-pbs':(disk/'queue/physical_block_size','512\n'),
            'duplicate-label':(disk/'sda1/uevent','PARTNAME=userdata\n'),
            'wrong-devt':(disk/'dev','8:16\n'),
            'mounted':(proc/'mounts','/dev/sda34 /mnt f2fs rw 0 0\n'),
            'empty-mounts':(proc/'mounts',''),
            'swap':(proc/'swaps','Filename Type Size Used Priority\n/dev/sda1 partition 100 0 -1\n'),
            'bad-swap-header':(proc/'swaps','not a swaps header\n'),
        }
        if case in changes: changes[case][0].write_text(changes[case][1])
        if case=='holder': (target/'holders/foreign').touch()
        if case=='missing-partition': (blocks/'sdd4').unlink()
        if case in ('wrong-controller','wrong-driver'):
            path=controller/('of_node' if case=='wrong-controller' else 'driver')
            path.unlink(); path.symlink_to(home/'elsewhere')
        if case=='wrong-lun':
            (disk/'device').unlink(); (disk/'device').symlink_to(controller/'0:0:0:1')
        if case=='missing-swaps': (proc/'swaps').unlink()
        if case=='missing-gpt': config=config.replace('CONFIG_SHIBA_UFS_GPT_TEST=y\n','')
        if case=='duplicate-gpt': config+='CONFIG_SHIBA_UFS_GPT_TEST=y\n'
        if case=='wrong-profile': config=config.replace('CONFIG_SHIBA_UFS_GPT_TEST=y','CONFIG_SHIBA_UFS_GPT_TEST=n')
        if case=='wrong-ro-profile': config=config.replace('CONFIG_SHIBA_UFS_READ_ONLY=y','CONFIG_SHIBA_UFS_READ_ONLY=n')
        for label,symbol in [('raw-prefix','PREFIX_WRITE_TEST'),('restore-profile','IMAGE_RESTORE_TEST'),('root-profile','ROOT_WRITE')]:
            if case==label: config+='CONFIG_SHIBA_UFS_'+symbol+'=y\n'
        if case.startswith('swap-disabled'):
            config=config.replace('CONFIG_SWAP=y','# CONFIG_SWAP is not set')
            if case=='swap-disabled': (proc/'swaps').unlink()
        (proc/'config.gz').write_bytes(gzip.compress(config.encode(),mtime=0))
        if case=='missing-config': (proc/'config.gz').unlink()
        code=source.replace('/sys/',str(sysfs)+'/').replace('/proc/',str(proc)+'/')
        code=code.replace('/run/shiba-gpt-original',str(ram)).replace('/dev/sda',str(dev/'sda'))
        code=code.replace('test -b ', 'test -f ')
        wrapper='''bb() {
  case "$1" in
    uname) printf '%s\\n' "$test_release"; [ "$test_failure" != uname ] ;;
    stat) printf '%s\\n' '8:0'; [ "$test_failure" != stat ] ;;
    *) '''+shlex.quote(args.busybox)+''' "$@"
       status=$?
       [ "$status" = 0 ] || return "$status"
       if [ "$test_failure" = of-node ] && [ "$1" = readlink ]; then
           case "${3-}" in */of_node) return 37 ;; esac
       fi
       if [ "$test_failure" = driver ] && [ "$1" = readlink ]; then
           case "${3-}" in */driver) return 37 ;; esac
       fi
       [ "$test_failure:$1" != zcat:zcat ] ;;
  esac
}'''
        code=code.replace('bb() { /bin/busybox "$@"; }',wrapper)
        environment=os.environ.copy()
        environment['SHIBA_DEBUG_TRIAL']='wrong' if case=='wrong-trial' else 'mainline-gpt-original-v1'
        environment['test_release']='wrong' if case=='wrong-release' else '7.3.0-rc7-shiba-gpt-original1'
        environment['test_failure']=case.removeprefix('failed-') if case.startswith('failed-') else 'none'
        result=subprocess.run([args.busybox,'sh','-c',code],env=environment,
                              capture_output=True,text=True,timeout=5)
        assert (result.returncode==0)==(case in ('valid','swap-disabled')),(case,result.returncode,result.stdout,result.stderr)
print(f'GPT preflight: {len(cases)} cases passed; actual shell with modeled sysfs/proc/device boundaries.')
