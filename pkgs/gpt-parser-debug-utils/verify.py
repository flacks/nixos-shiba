"""Qualify the actual relocated ARM payload without opening a device."""
from pathlib import Path
import json
import os
import platform
import re
import subprocess
import sys

BINARIES = ('dropbear', 'dropbearkey', 'shiba-ufs-gpt', 'shiba-gpt-receive', 'shiba-gpt-parser-loop')
SCRIPTS = ('libexec/gpt-debug-init.sh', 'libexec/ram-debug-sshd.sh',
           'libexec/ufs-gpt-preflight.sh', 'lib/gpt-debug-runtime.sh',
           'lib/ram-debug-runtime.sh', 'lib/watchdog-runtime.sh')


def main(output):
    assert platform.machine() == 'aarch64', 'Native ARM execution required'
    assert output.is_absolute() and output.is_dir()
    assert {p.name for p in (output / 'bin').iterdir()} == set(BINARIES)
    loader = output / 'lib/ld-linux-aarch64.so.1'
    assert loader.is_file()
    env = {k: v for k, v in os.environ.items()
           if not k.startswith('LD_') and k not in ('SHIBA_DEBUG_TRIAL', 'SHIBA_DEBUG_WATCHDOG')}
    records = {}
    for name in BINARIES:
        binary = output / 'bin' / name
        assert binary.is_file() and os.access(binary, os.X_OK)
        header = subprocess.check_output(['readelf', '-h', str(binary)], text=True)
        assert re.search(r'^\s*Machine:\s+AArch64\s*$', header, re.M), name
        assert re.search(r'^\s*Type:\s+(?:EXEC|DYN)\b', header, re.M), name
        interpreter = subprocess.check_output(['patchelf', '--print-interpreter', str(binary)], text=True).strip()
        rpath = subprocess.check_output(['patchelf', '--print-rpath', str(binary)], text=True).strip()
        assert interpreter == str(loader) and rpath == str(output / 'lib'), name
        resolution = subprocess.check_output([str(loader), '--list', str(binary)], env=env, text=True, timeout=10)
        libraries = []
        for line in resolution.splitlines():
            if '=>' in line:
                path = line.split('=>', 1)[1].split()[0]
                assert path.startswith(str(output / 'lib') + '/') and Path(path).is_file(), (name, line)
                libraries.append(Path(path).name)
        assert 'libc.so.6' in libraries, name
        records[name] = {'interpreter': interpreter, 'rpath': rpath, 'libraries': sorted(libraries)}
    for script in SCRIPTS:
        assert (output / script).is_file(), script
    refusals = {}
    for name in BINARIES[2:]:
        result = subprocess.run([str(output / 'bin' / name), 'forbidden-argument'],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                env=env, timeout=10, close_fds=True)
        assert result.returncode == 1 and not result.stderr, (name, result)
        record = json.loads(result.stdout)
        if name == 'shiba-gpt-parser-loop':
            assert record['kind'] == name and record['status'] == 'refused', record
            for field in ('cases_started', 'cases_passed', 'loops_configured', 'loops_retired',
                          'logical_bytes', 'pwrite_bytes', 'media_writes'):
                assert record[field] == 0, (field, record)
            assert record['cases'] == [] and record['retirement'] == 'verified'
        else:
            assert record['gate'] == 'cohort' and record['accepted'] is False, record
            if name == 'shiba-ufs-gpt':
                assert record['write_calls'] == 0 and record['flush_calls'] == 0
            else:
                assert record['bytes'] == 0 and record['publication_attempted'] == 0 and record['published'] == 0
        refusals[name] = record
    print(json.dumps({'native_relocation_accepted': True, 'system': 'aarch64-linux',
                      'executables': records, 'safe_entry_refusals': refusals,
                      'scope': 'actual native loader and entry refusal; no device or packed-image acceptance'}))


if __name__ == '__main__':
    assert len(sys.argv) == 2
    main(Path(sys.argv[1]))
