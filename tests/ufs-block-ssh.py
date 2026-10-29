"""Exercise new PID1/SSH dispatch gates before enabling any writable profile."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
sshd = (root / "tools/ram-debug-sshd.sh").read_text()
init = (root / "tools/ram-debug-init.sh").read_text()
pattern = r'^if \[ "\$trial" = mainline-ufs-block-write-75 \]; then\n.*?^fi$'
gate = re.search(pattern, sshd, re.M | re.S)
dispatch = re.search(pattern, init, re.M | re.S)
assert gate and dispatch, "Missing block writer ownership/SSH gate"
assert sshd.index(gate.group()) < sshd.index('/bin/dropbearkey -t')
assert init.index(dispatch.group()) < init.index('if bb mount -t configfs')
assert 'timeout' not in dispatch.group()
for trial in ('mainline-ram-debug-68', 'mainline-ufs-read-only-71',
              'mainline-ufs-bounded-write-73', 'mainline-ufs-block-write-75'):
    with tempfile.TemporaryDirectory(prefix='shiba-block-ssh-') as tmp:
        p = Path(tmp)
        body = gate.group().replace('/run/ufs-block/result.json', str(p / 'result.json'))
        code = 'trial=$1\nbb() { sleep 0.01; }\nemit() { :; }\n' + body + '\nprintf READY\n'
        child = subprocess.Popen(['sh', '-c', code, 'gate', trial],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        block = trial.endswith('75')
        if block:
            time.sleep(.05)
            assert child.poll() is None
            (p / 'result.json').write_text('{"accepted":false}\n')
        stdout, stderr = child.communicate(timeout=3)
        assert child.returncode == 0 and stdout == 'READY', (trial, stdout, stderr)
        worker = p / 'worker'
        worker.write_text('#!/bin/sh\nprintf WORKER >>"$MODEL/called"\n')
        body = dispatch.group().replace('/libexec/ufs-block-worker.sh', str(worker)).replace(
            '/run/ufs-block-worker.log', str(p / 'worker.log'))
        code = 'trial=$1\nemit() { :; }\n' + body + '\nwait\n'
        result = subprocess.run(['sh', '-c', code, 'dispatch', trial],
                                env={**os.environ, 'MODEL': str(p)},
                                capture_output=True, text=True, timeout=3)
        assert result.returncode == 0 and (p / 'called').exists() is block
print('block75 PID1-before-networking and SSH-after-retirement gates pass; old dispatches unchanged')
