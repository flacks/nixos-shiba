"""Run actual init trial selection and UFS-worker dispatch on disposable files."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

source = (Path(__file__).parents[1] / 'tools/ram-debug-init.sh').read_text()
selector = re.search(r'^case "\$trial" in\n.*?^esac$', source, re.M | re.S).group()
dispatch = re.search(r'^if \[ "\$trial" = mainline-ufs-read-only-\d+ \].*?^fi$', source, re.M | re.S).group()
for trial, serial, worker in [
    ('mainline-ram-debug-68', 'shiba-debug68', False),
    ('mainline-ufs-read-only-71', 'shiba-ufs71', True),
    ('mainline-ufs-bounded-write-73', 'shiba-ufs73', False),
    ('unknown', 'shiba-invalid', False),
]:
    with tempfile.TemporaryDirectory(prefix='shiba-trial-') as tmp:
        root = Path(tmp)
        probe = root / 'probe'
        probe.write_text('#!/bin/sh\nexit 0\n')
        probe.chmod(0o755)
        code = '''trial=$1
bb() { printf '%s\\n' "$*" >>"$SHIBA_TEST_CALLS"; }
emit() { printf '%s\\n' "$*" >>"$SHIBA_TEST_EVENTS"; }
'''
        code += selector + '\n' + dispatch.replace('/libexec/ufs-read-only-probe.sh', str(probe)).replace('/run/ufs-probe.log', str(root / 'log'))
        code += '\nwait\nprintf "%s %s\\n" "$trial" "$usb_serial"\n'
        result = subprocess.run(['sh', '-c', code, 'sh', trial], capture_output=True, text=True,
                                env={**os.environ, 'SHIBA_TEST_CALLS': str(root / 'calls'),
                                     'SHIBA_TEST_EVENTS': str(root / 'events')}, check=True)
        expected_trial = 'invalid' if trial == 'unknown' else trial
        assert result.stdout.strip() == expected_trial + ' ' + serial, result.stdout
        assert (root / 'calls').exists() == worker
        assert (root / 'events').exists() == worker
        if worker:
            assert (root / 'calls').read_text().strip() == 'timeout -s KILL 40 /bin/sh ' + str(probe)
            assert (root / 'events').read_text().startswith('SHIBA_UFS_PROBE_STARTED trial=' + trial + ' pid=')
print('trial dispatch: default68, read71, prefix73, invalid; actual shell selector and read71 trigger passed')
