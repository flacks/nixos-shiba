"""Run the actual init with native BusyBox and modeled mount/kmsg boundaries.

Console unavailability is modeled by a directory at its pathname (EISDIR),
not claimed as a reproduction of the target's ENODEV or PID1 state.
"""
from pathlib import Path
import argparse
import os
import select
import signal
import subprocess
import tempfile
import time

parser = argparse.ArgumentParser()
parser.add_argument('source', type=Path)
parser.add_argument('--trial', default='mainline-acpm-init-33')
parser.add_argument('--busybox', type=Path, required=True,
                    help='Native BusyBox executable (the target ARM binary is not run here)')
args = parser.parse_args()
busybox = args.busybox.resolve()
release = '7.3.0-rc7-shiba-acpmmeta1'

with tempfile.TemporaryDirectory(prefix='shiba-init-sink-') as directory:
    root = Path(directory)
    for name in ['dev', 'proc', 'sys']:
        (root/name).mkdir()
    (root/'dev/console').mkdir()
    (root/'proc/uptime').write_text('2.00 0.00\n')
    os.mkfifo(root/'dev/kmsg')
    fd = os.open(root/'dev/kmsg', os.O_RDWR | os.O_NONBLOCK)
    shim = root/'busybox-shim'
    shim.write_text('#!/bin/sh\ncase "$1" in\n'
                    'mount) printf "%s\\n" "$*" >>"'+str(root/'mounts')+'"; exit 0;;\n'
                    'uname) printf "%s\\n" "'+release+'"; exit 0;;\n'
                    'sleep) exec '+str(busybox)+' sleep 0.02;;\n'
                    '*) exit 91;;\nesac\n')
    shim.chmod(0o755)
    source = args.source.read_text().replace('/bin/busybox', str(shim))
    for name in ['dev', 'proc', 'sys']:
        source = source.replace('/'+name, str(root/name))
    rendered = root/'init'
    rendered.write_text(source)
    process = subprocess.Popen([str(busybox), 'sh', str(rendered)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True)
    data = b''
    try:
        until = time.monotonic()+0.6
        while time.monotonic() < until:
            if select.select([fd], [], [], 0.02)[0]:
                data += os.read(fd, 65536)
            if b'SHIBA_MAINLINE_ALIVE' in data:
                break
    finally:
        os.killpg(process.pid, signal.SIGTERM)
        process.communicate(timeout=2)
        os.close(fd)
    expected = [f'<6>SHIBA_MAINLINE_INIT_REACHED trial={args.trial} release={release}',
                f'<6>SHIBA_ACPM_CAPTURE_INIT trial={args.trial}',
                f'<6>SHIBA_MAINLINE_ALIVE trial={args.trial} uptime=2.00']
    lines = data.decode().splitlines()
    assert lines[:3] == expected, f'Init markers did not reach kmsg with console unavailable: {lines[:3]}'
    mounts = (root/'mounts').read_text().splitlines()
    assert mounts == [f'mount -t {fs} {fs} {root/path}' for fs, path in
                      [('devtmpfs', 'dev'), ('proc', 'proc'), ('sysfs', 'sys')]], mounts
    print('Actual init reaches kmsg with console unavailable: 3 markers, 3 modeled mounts')
