"""Actual SSH gate and PID1 dispatch: no raw-command peer before retirement."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
sshd = (root / "tools/ram-debug-sshd.sh").read_text()
match = re.search(r'^if \[ "\$trial" = mainline-ufs-bounded-write-73 \]; then\n.*?^fi$', sshd, re.M | re.S)
assert match, "Missing SSH gate for the sole local raw-command producer"
assert sshd.index(match.group()) < sshd.index('/bin/dropbearkey -t'), "SSH identity/server exposed before worker retirement"
init = (root / "tools/ram-debug-init.sh").read_text()
dispatch = re.search(r'^if \[ "\$trial" = mainline-ufs-bounded-write-73 \]; then\n.*?^fi$', init, re.M | re.S)
assert dispatch, "Missing PID1-owned worker dispatch"
assert init.index(dispatch.group()) < init.index('if bb mount -t configfs'), "Worker must start before networking"
assert 'timeout' not in dispatch.group(), "Never time out or kill the write worker"
for trial in ("mainline-ram-debug-68", "mainline-ufs-read-only-71", "mainline-ufs-bounded-write-73"):
    with tempfile.TemporaryDirectory(prefix="shiba-prefix-ssh-") as tmp:
        p = Path(tmp)
        gate = match.group().replace('/run/ufs-prefix/result.json', str(p / 'result.json'))
        code = 'trial=$1\nbb() { sleep 0.01; }\nemit() { :; }\n' + gate + '\nprintf "%s\\n" READY\n'
        child = subprocess.Popen(['sh', '-c', code, 'gate', trial], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if trial.endswith('73'):
            time.sleep(0.05)
            assert child.poll() is None, "SSH gate passed before worker completion"
            (p / 'result.json').write_text('{"accepted":false}\n')
        stdout, stderr = child.communicate(timeout=3)
        assert child.returncode == 0 and stdout.strip() == 'READY', (trial, stdout, stderr)
        worker = p / 'worker'
        worker.write_text('#!/bin/sh\nprintf WORKER >>"$MODEL/worker-called"\n')
        readprobe = p / 'readprobe'
        readprobe.write_text('#!/bin/sh\nexit 0\n')
        body = dispatch.group().replace('/libexec/ufs-prefix-worker.sh', str(worker)).replace('/libexec/ufs-read-only-probe.sh', str(readprobe)).replace('/run/ufs-prefix-worker.log', str(p/'worker.log')).replace('/run/ufs-probe.log', str(p/'probe.log'))
        code = 'trial=$1\nbb() { :; }\nemit() { :; }\n' + body + '\nwait\n'
        result = subprocess.run(['sh','-c',code,'dispatch',trial], env={**os.environ,'MODEL':str(p)}, capture_output=True,text=True,timeout=3)
        assert result.returncode == 0 and (p/'worker-called').exists() is trial.endswith('73'), (trial,result.stderr)
print('actual PID1 dispatch and delayed SSH: debug68/read71 unchanged; write73 waits for terminal local worker')
