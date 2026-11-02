"""Execute entry refusals and FD isolation; private stub libraries, no device I/O."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--busybox')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
entry = root / 'tools/ufs-reopen-worker.sh'
assert entry.is_file(), 'Missing read-only reopen entry point'
shell = [args.busybox, 'sh'] if args.busybox else ['/bin/sh']
with tempfile.TemporaryDirectory(prefix='shiba-reopen-entry-') as tmp:
    home = Path(tmp)
    code = entry.read_text()
    for name in ('policy', 'transaction', 'device'):
        code = code.replace('/lib/ufs-reopen-' + name + '.sh', str(home / (name + '.sh')))
        (home / (name + '.sh')).write_text('exit 93\n')
    adapted = home / 'entry.sh'
    adapted.write_text(code)
    env = {**os.environ, 'SHIBA_DEBUG_TRIAL': ''}
    cases = 0
    for argv, trial, expected in [(['unexpected'], '', 64), ([], '', 78), ([], 'wrong', 78)]:
        run = subprocess.run([*shell, str(adapted), *argv],
                             env={**env, 'SHIBA_DEBUG_TRIAL': trial},
                             capture_output=True, text=True, timeout=5)
        assert run.returncode == expected, (argv, trial, run.returncode, run.stderr)
        cases += 1
    for name in ('policy', 'transaction'):
        (home / (name + '.sh')).write_text(':\n')
    (home / 'device.sh').write_text('''ufs_reopen_main() {
    [ "$#" = 0 ] && [ "$PATH:$LC_ALL" = /bin:C ] || return 94
    [ ! -e "/proc/$$/fd/3" ] || return 95
    [ "$SHIBA_UFS_REOPEN_CIPHERTEXT_SHA256" = EXPECTED ] || return 96
    return 37
}
'''.replace('EXPECTED', shlex.quote('c' * 64)))
    launcher = home / 'launch.sh'
    launcher.write_text('exec 3>"$1"\nshift\nexec "$@"\n')
    run = subprocess.run([*shell, str(launcher), str(home / 'fd3'), *shell, str(adapted)],
                         env={**env, 'SHIBA_DEBUG_TRIAL': 'mainline-ufs-image-restore-v1',
                              'SHIBA_UFS_REOPEN_CIPHERTEXT_SHA256': 'c' * 64},
                         capture_output=True, text=True, timeout=5)
    assert run.returncode == 37, (run.returncode, run.stdout, run.stderr)
    cases += 1
    # Use the maintained libraries for the real host-kernel refusal. That gate
    # stops before any target, mount or worker-home access on a non-Shiba host.
    code = entry.read_text()
    for name in ('policy', 'transaction', 'device'):
        code = code.replace('/lib/ufs-reopen-' + name + '.sh',
                            str(root / 'tools' / ('ufs-reopen-' + name + '.sh')))
    if args.busybox:
        code = code.replace('/bin/busybox', shlex.quote(args.busybox))
    adapted.write_text(code)
    run = subprocess.run([*shell, str(adapted)],
                         env={**env, 'SHIBA_DEBUG_TRIAL': 'mainline-ufs-image-restore-v1',
                              'SHIBA_UFS_REOPEN_CIPHERTEXT_SHA256': 'c' * 64},
                         capture_output=True, text=True, timeout=5)
    assert run.returncode == 78, (run.returncode, run.stdout, run.stderr)
    cases += 1
print(json.dumps({'passed': True, 'cases': cases,
                  'scope': 'actual entry refusals/foreground exit/FD3 isolation; private library stubs; no device I/O'}))
