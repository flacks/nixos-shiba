"""Actual packed ash worker with modeled kernel interfaces in a private chroot.

Root/aarch64 under private mount/net/PID namespaces. Fake block nodes are only
statted; every loop/DM/mkfs/mount command is an explicit test adapter.
"""
from pathlib import Path
import json
import os
import platform
import shutil
import shlex
import stat
import subprocess
import sys
import tempfile

source = Path(__file__).resolve().parents[1]
assert (source/'tools/crypto-ram-device.sh').is_file(), 'RAM crypto device adapter is missing'
assert platform.machine() == 'aarch64' and os.geteuid() == 0
assert os.readlink('/proc/self/ns/net') != sys.argv[2]
busybox = Path(sys.argv[1]).resolve()
if len(sys.argv) == 3:
    # This uses the real procfs mounted by unshare, before any modeled chroot.
    assert os.getpid() == 1
    gate = f'bb() {{ {shlex.quote(str(busybox))} "$@"; }}; . {shlex.quote(str(source/"tools/crypto-ram-policy.sh"))}; ramcrypto_parent_is_pid1'
    direct = subprocess.run([str(busybox),'sh','-c',gate],capture_output=True,text=True,timeout=5)
    assert direct.returncode == 0, ('real PID1 direct child refused',direct.returncode,direct.stderr)
    nested = subprocess.run([sys.executable,'-c',
                             'import subprocess,sys;raise SystemExit(subprocess.run(sys.argv[1:]).returncode)',
                             str(busybox),'sh','-c',gate],capture_output=True,text=True,timeout=5)
    assert nested.returncode != 0, 'A nested worker must not claim PID1 parentage'
    cases = ['success','writable-ufs','occupied-loop','wrong-loop-node','wrong-accepted',
             'wrong-error','corrupt','foreign-mapper','foreign-mount','unmount-failure','close-failure']
    for case in cases:
        result = subprocess.run([sys.executable,__file__,str(busybox),sys.argv[2],case],
                                capture_output=True,text=True,timeout=30)
        assert result.returncode == 0, (case,result.stdout,result.stderr)
        print(result.stdout.strip(),flush=True)
    print(json.dumps(dict(passed=True,cases=len(cases),scope='native modeled worker; no device opened')))
    raise SystemExit(0)
scenario = sys.argv[3]

with tempfile.TemporaryDirectory(prefix='shiba-crypto-worker-', dir='/dev/shm') as temporary:
    root = Path(temporary)
    for name in ['bin', 'dev/mapper', 'lib', 'libexec', 'run/watchdog', 'proc/self',
                 'proc/1/fd', 'sys/class/block', 'sys/class/watchdog/watchdog0',
                 'sys/devices/virtual/block/loop0/loop', 'sys/block', 'sys/dev/block', 'model']:
        (root/name).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(busybox, root/'real-busybox'); (root/'real-busybox').chmod(0o755)
    (root/'bin/sh').symlink_to('/real-busybox')
    for name in ['policy', 'transaction', 'device']:
        shutil.copyfile(source/f'tools/crypto-ram-{name}.sh', root/f'lib/crypto-ram-{name}.sh')
    shutil.copyfile(source/'tools/crypto-ram-worker.sh', root/'libexec/crypto-ram-worker.sh')
    (root/'proc/self/mountinfo').write_text('')
    (root/'proc/self/status').write_text('Name:\tsh\nPPid:\t1\n')
    (root/'proc/1/fd/3').symlink_to('/dev/watchdog0')
    (root/'run/watchdog/status').write_text('owner_pid=1\nfeeding=1\n')
    for key, value in {'state': 'active', 'timeout': '60', 'nowayout': '1'}.items():
        (root/'sys/class/watchdog/watchdog0'/key).write_text(value+'\n')
    for name in ['sda', 'sdb', 'sdc', 'sdd', *[f'sda{i}' for i in range(1,63)]]:
        (root/'sys/class/block'/name).mkdir(); (root/'sys/class/block'/name/'ro').write_text('1\n')
    (root/'sys/block/loop0').symlink_to('/sys/devices/virtual/block/loop0')
    (root/'sys/dev/block/7:0').symlink_to('/sys/devices/virtual/block/loop0')
    (root/'sys/devices/virtual/block/loop0/ro').write_text('0\n')
    os.mknod(root/'dev/loop0', stat.S_IFBLK|0o600, os.makedev(7,0))
    if scenario == 'wrong-loop-node':
        (root/'dev/loop0').unlink(); os.mknod(root/'dev/loop0', stat.S_IFBLK|0o600, os.makedev(8,0))
    if scenario == 'occupied-loop':
        (root/'sys/devices/virtual/block/loop0/loop/backing_file').write_text('/unrelated/image.luks\n')
    if scenario == 'writable-ufs': (root/'sys/class/block/sda1/ro').write_text('0\n')
    (root/'model/scenario').write_text(scenario+'\n')
    (root/'dev/kmsg').touch(mode=0o600)
    with (root/'dev/zero').open('wb') as output:
        output.truncate(64*1024*1024)
    adapter = root/'model/command.sh'
    adapter.write_text('''#!/bin/sh
set -eu
tool=$1; shift
bb() { /real-busybox "$@"; }
scenario=$(bb cat /model/scenario)
printf '%s %s\n' "$tool" "$*" >>/model/commands
case "$tool" in
    uname) echo 7.3.0-rc7-shiba-crypto-ram1 ;;
    losetup)
        if [ "$1" = -d ]; then
            [ "$2" = /dev/loop0 ]
            bb rm /sys/block/loop0/loop/backing_file /sys/block/loop0/loop/offset /sys/block/loop0/loop/sizelimit /sys/block/loop0/loop/autoclear
        else
            [ "$1" = /dev/loop0 ] && [ "$2" = /run/shiba-crypto-ram/work/backing.luks ]
            printf '%s\n' "$2" >/sys/block/loop0/loop/backing_file
            for field in offset sizelimit autoclear; do echo 0 >"/sys/block/loop0/loop/$field"; done
        fi ;;
    cryptsetup)
        case "$1" in
            luksFormat) bb touch /model/formatted ;;
            open)
                case " $* " in *" /run/shiba-crypto-ram/wrong "*)
                    if [ "$scenario" = wrong-error ]; then printf 'Device access denied\n' >&2; exit 2; fi
                    if [ "$scenario" != wrong-accepted ]; then
                        printf 'No key available with this passphrase.\n' >&2; exit 2
                    fi ;; esac
                [ -f /model/formatted ] && [ ! -e /dev/mapper/shiba-ram-crypto-80 ]
                bb mkdir -p /sys/devices/virtual/block/dm-0/dm /sys/devices/virtual/block/dm-0/slaves
                echo shiba-ram-crypto-80 >/sys/devices/virtual/block/dm-0/dm/name
                echo CRYPT-LUKS2-public-shiba-ram-crypto-80 >/sys/devices/virtual/block/dm-0/dm/uuid
                echo 253:0 >/sys/devices/virtual/block/dm-0/dev
                echo 98304 >/sys/devices/virtual/block/dm-0/size
                echo 0 >/sys/devices/virtual/block/dm-0/ro
                bb ln -s /sys/devices/virtual/block/loop0 /sys/devices/virtual/block/dm-0/slaves/loop0
                bb ln -s /sys/devices/virtual/block/dm-0 /sys/block/dm-0
                bb ln -s /sys/devices/virtual/block/dm-0 /sys/dev/block/253:0
                bb mknod /dev/dm-0 b 253 0
                bb ln -s ../dm-0 /dev/mapper/shiba-ram-crypto-80
                if [ "$scenario" = foreign-mapper ]; then
                    bb mkdir /sys/devices/virtual/block/loop1
                    bb rm /sys/devices/virtual/block/dm-0/slaves/loop0
                    bb ln -s /sys/devices/virtual/block/loop1 /sys/devices/virtual/block/dm-0/slaves/loop0
                fi ;;
            close)
                [ "$scenario" != close-failure ] || exit 37
                bb rm /dev/mapper/shiba-ram-crypto-80 /dev/dm-0 /sys/block/dm-0 /sys/dev/block/253:0
                bb rm -r /sys/devices/virtual/block/dm-0 ;;
            *) exit 91 ;;
        esac ;;
    dmsetup) [ "$1" = status ]; echo '0 98304 crypt' ;;
    mke2fs) [ "$*" != '' ]; bb touch /model/filesystem ;;
    e2fsck) [ -f /model/filesystem ] ;;
    mount)
        if [ "$2" = tmpfs ]; then
            printf '66 60 0:111 / /run/shiba-crypto-ram/work rw - tmpfs tmpfs rw\n' >>/proc/self/mountinfo
        else
            [ "$2" = ext4 ] && [ -e /dev/mapper/shiba-ram-crypto-80 ]
            [ ! -f /model/proof.dat ] || bb cp /model/proof.dat /run/shiba-crypto-ram/mnt/proof.dat
            if [ "$scenario" = corrupt ] && [ -f /model/proof.dat ]; then
                printf 'corrupt\n' >/run/shiba-crypto-ram/mnt/proof.dat
            fi
            device=253:0
            [ "$scenario" != foreign-mount ] || device=8:0
            printf '77 60 %s / /run/shiba-crypto-ram/mnt rw - ext4 /dev/mapper/shiba-ram-crypto-80 rw\n' "$device" >>/proc/self/mountinfo
        fi ;;
    umount)
        if [ "$scenario:$1" = unmount-failure:/run/shiba-crypto-ram/mnt ]; then exit 37; fi
        if [ "$1" = /run/shiba-crypto-ram/mnt ] && [ -f /run/shiba-crypto-ram/mnt/proof.dat ]; then
            bb mv /run/shiba-crypto-ram/mnt/proof.dat /model/proof.dat
        fi
        if [ "$1" = /run/shiba-crypto-ram/work ]; then
            bb rm -f /run/shiba-crypto-ram/work/backing.luks
        fi
        bb awk -v path="$1" '$5 != path' /proc/self/mountinfo >/proc/self/mountinfo.tmp
        bb mv /proc/self/mountinfo.tmp /proc/self/mountinfo ;;
    *) exit 92 ;;
esac
''')
    adapter.chmod(0o755)
    (root/'bin/busybox').write_text('''#!/bin/sh
tool=$1; shift
case "$tool" in
    uname|losetup|mount|umount) exec /bin/sh /model/command.sh "$tool" "$@" ;;
    *) exec /real-busybox "$tool" "$@" ;;
esac
'''); (root/'bin/busybox').chmod(0o755)
    for name in ['cryptsetup', 'dmsetup', 'mke2fs', 'e2fsck']:
        (root/'bin'/name).write_text(f'#!/bin/sh\nexec /bin/sh /model/command.sh {name} "$@"\n')
        (root/'bin'/name).chmod(0o755)
    # Real stat on a harmless unopenable block node: mapper nodes normally use
    # symlinks, so device identity must refer to the node behind the alias.
    os.mknod(root/'dev/probe', stat.S_IFBLK|0o600, os.makedev(253,9))
    (root/'dev/mapper/probe').symlink_to('../probe')
    probe = subprocess.run(['chroot',str(root),'/bin/sh','-c',
                            '. /lib/crypto-ram-device.sh; bb() { /bin/busybox "$@"; }; ramcrypto_dev_number /dev/mapper/probe'],
                           capture_output=True,text=True,timeout=5)
    assert probe.returncode == 0 and probe.stdout.strip() == '253:9', (probe.returncode,probe.stdout,probe.stderr)
    (root/'dev/mapper/probe').unlink(); (root/'dev/probe').unlink()
    result = subprocess.run(['chroot',str(root),'/bin/sh','/libexec/crypto-ram-worker.sh'],
                            env={'PATH':os.environ['PATH'],'SHIBA_DEBUG_TRIAL':'mainline-ram-crypto-80'},
                            capture_output=True,text=True,timeout=30)
    record = root/'run/shiba-crypto-ram/result.json'
    diagnostics = dict(exit=result.returncode,stdout=result.stdout,stderr=result.stderr,
                       result=record.read_text() if record.exists() else None,
                       markers=(root/'dev/kmsg').read_text(),
                       mountinfo=(root/'proc/self/mountinfo').read_text(),
                       mapper_link=os.readlink(root/'dev/mapper/shiba-ram-crypto-80')
                           if (root/'dev/mapper/shiba-ram-crypto-80').is_symlink() else None)
    if scenario in ['writable-ufs','occupied-loop','wrong-loop-node']:
        assert result.returncode == 78 and not record.exists() and not (root/'model/formatted').exists(), diagnostics
        gate = {'writable-ufs':'ufs-read-only','occupied-loop':'loop-unused','wrong-loop-node':'loop-device'}[scenario]
        assert f'gate={gate}' in result.stderr, diagnostics
        if scenario == 'occupied-loop':
            assert (root/'sys/devices/virtual/block/loop0/loop/backing_file').read_text() == '/unrelated/image.luks\n'
        print(json.dumps(dict(passed=True,case=scenario,preflight_refused=True)))
        raise SystemExit(0)
    assert record.is_file(), diagnostics
    data = json.loads(record.read_text())
    expected_ok = scenario == 'success'
    assert data['accepted'] == expected_ok and result.returncode == (0 if expected_ok else 1), diagnostics
    assert data['transaction_exit'] == (0 if expected_ok else 1), diagnostics
    if scenario in ['success','wrong-accepted','wrong-error','corrupt']:
        assert data['cleanup_exit'] == 0, diagnostics
        assert not (root/'dev/mapper/shiba-ram-crypto-80').exists()
        assert not (root/'sys/devices/virtual/block/loop0/loop/backing_file').exists()
        assert (root/'proc/self/mountinfo').read_text() == ''
    else:
        assert data['cleanup_exit'] == 1, diagnostics
        assert (root/'dev/mapper/shiba-ram-crypto-80').exists()
        assert (root/'sys/devices/virtual/block/loop0/loop/backing_file').exists()
        commands=(root/'model/commands').read_text()
        assert 'losetup -d' not in commands
        if scenario == 'foreign-mapper': assert not (root/'model/filesystem').exists()
        if scenario == 'foreign-mount': assert 'umount ' not in commands
    print(json.dumps(dict(passed=True,case=scenario,scope='actual packed ash; modeled devices; no device opened',result=data)))
