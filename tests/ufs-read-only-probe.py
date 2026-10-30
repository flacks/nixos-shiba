"""Run the probe on disposable sysfs/files; replace only device type and paths."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

source = Path(os.environ.get('SHIBA_UFS_PROBE_SOURCE', str(Path(__file__).parents[1] / 'tools/ufs-read-only-probe.sh'))).read_text()
normal_block = sys.argv[1:] == ['--normal-block']
ram_crypto = sys.argv[1:] == ['--ram-crypto']
assert not sys.argv[1:] or normal_block or ram_crypto
trial = ('mainline-ufs-block-write-75' if normal_block else
         'mainline-ram-crypto-80' if ram_crypto else 'mainline-ufs-read-only-71')
busybox = shutil.which('busybox') or 'command'
results = []
for case in ('success', 'writable', 'invalid-label', 'missing-lun', 'duplicate-label', 'wrong-size', 'short-read', 'different-read'):
    with tempfile.TemporaryDirectory(prefix='shiba-ufs-probe-') as tmp:
        p = Path(tmp)
        blocks = p / 'blocks'
        blocks.mkdir()
        (p / 'dev').mkdir()
        (p / 'run').mkdir()
        (p / 'kmsg').touch()
        for name in ('sda', 'sdb', 'sdc', 'sdd', 'sda23'):
            b = blocks / name
            b.mkdir()
            (b / 'size').write_text('131072\n')
            (b / 'ro').write_text('1\n')
            (b / 'uevent').write_text('')
            if normal_block and name in ('sda', 'sda23'):
                (b / 'ro').write_text('0\n')
        b = blocks / 'sda23'
        (b / 'partition').write_text('23\n')
        (b / 'start').write_text('10240\n')
        (b / 'uevent').write_text('PARTNAME=boot_b\n')
        (p / 'dev/sda23').write_bytes(b'A' * 65536)
        if case == 'writable':
            (blocks / 'sdc/ro').write_text('0\n')
        elif case == 'invalid-label':
            (b / 'uevent').write_text('PARTNAME=boot_b\nPARTNAME=bad label\n')
        elif case == 'missing-lun':
            shutil.rmtree(blocks / 'sdd')
        elif case == 'duplicate-label':
            (blocks / 'sda22').mkdir()
            for key, value in {'ro': '1', 'size': '131072', 'start': '5120', 'partition': '22', 'uevent': 'PARTNAME=boot_b'}.items():
                (blocks / 'sda22' / key).write_text(value + '\n')
        elif case == 'wrong-size':
            (b / 'size').write_text('4096\n')
        elif case == 'short-read':
            (p / 'dev/sda23').write_bytes(b'A' * 4096)
        code = source.replace('export PATH=/bin', 'export PATH="$SHIBA_PROBE_HOST_PATH"')
        code = code.replace('/sys/class/block/', str(blocks) + '/')
        code = code.replace('/dev/kmsg', str(p / 'kmsg'))
        code = code.replace('/dev/$boot', str(p / 'dev') + '/$boot')
        code = code.replace('/run/', str(p / 'run') + '/')
        code = code.replace('test -b ', 'test -f ')
        # Keep direct reads real. Sleep is skipped; a changed second read is a fixture fault.
        wrapper = r'''bb() {
    if [ "$1" = sleep ]; then return 0; fi
    if [ "$1" = dd ]; then
        echo "$*" >>'DD_LOG'
        case "$*" in *if=INPUT*of=OUTPUT*bs=4096*count=16*iflag=direct*) ;; *) exit 91 ;; esac
    fi
    'BUSYBOX' "$@"
    rc=$?
    if [ "$1" = dd ] && [ 'CASE' = different-read ]; then
        printf B | 'BUSYBOX' dd of='INPUT' bs=1 count=1 conv=notrunc 2>/dev/null
    fi
    return "$rc"
}'''
        wrapper = wrapper.replace('DD_LOG', str(p / 'reads')).replace('INPUT', str(p / 'dev/sda23'))
        wrapper = wrapper.replace('OUTPUT', str(p / 'run/ufs/boot-b-')).replace('BUSYBOX', busybox).replace('CASE', case)
        code = code.replace('bb() { /bin/busybox "$@"; }', wrapper)
        script = p / 'probe.sh'
        script.write_text(code)
        run = subprocess.run(['sh', str(script)], text=True, capture_output=True, timeout=10,
                             env={**os.environ, 'SHIBA_PROBE_HOST_PATH': os.environ['PATH'], 'SHIBA_DEBUG_TRIAL': trial})
        log = (p / 'kmsg').read_text()
        # kmsg is a message sink; a regular file retains only the last emission.
        if case == 'success':
            assert run.returncode == 0 and 'SHIBA_UFS_READ_PROOF' in log, (run.stderr, log)
        else:
            assert run.returncode != 0 and 'SHIBA_UFS_READ_PROOF' not in log, (case, run.stderr, log)
        reads = (p / 'reads').read_text().splitlines() if (p / 'reads').exists() else []
        assert len(reads) == (2 if case in ('success', 'short-read', 'different-read') else 0), (case, reads)
        results.append({'case': case, 'exit': run.returncode, 'direct_reads': len(reads)})
print(json.dumps({'cases': results, 'scope': 'actual shell; sysfs/block type modeled; direct reads use disposable files'}, indent=2))
