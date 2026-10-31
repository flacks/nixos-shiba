"""Check the actual relocated native payload, without storage access."""
from pathlib import Path
import json
import os
import platform
import re
import subprocess
import sys

BINARIES = (
    'dropbear', 'dropbearkey', 'cryptsetup', 'dmsetup', 'mke2fs', 'e2fsck', 'debugfs',
    'shiba-ufs-fs-flush', 'shiba-ufs-image-restore', 'shiba-ufs-image-receive',
)
HELPERS = BINARIES[7:]


def main(output):
    assert platform.machine() == 'aarch64', 'Native ARM execution required'
    assert output.is_absolute() and output.is_dir()
    assert {p.name for p in (output / 'bin').iterdir()} == set(BINARIES)
    loader = output / 'lib/ld-linux-aarch64.so.1'
    assert loader.is_file()
    environment = {k: v for k, v in os.environ.items()
                   if k not in ('LD_PRELOAD', 'LD_LIBRARY_PATH', 'LD_AUDIT', 'SHIBA_DEBUG_TRIAL')}
    checks = {}
    for name in BINARIES:
        binary = output / 'bin' / name
        assert binary.is_file() and os.access(binary, os.X_OK)
        header = subprocess.check_output(['readelf', '-h', str(binary)], text=True)
        assert re.search(r'^\s*Machine:\s+AArch64\s*$', header, re.M), name
        assert re.search(r'^\s*Type:\s+(?:EXEC|DYN)\b', header, re.M), name
        interpreter = subprocess.check_output(['patchelf', '--print-interpreter', str(binary)], text=True).strip()
        rpath = subprocess.check_output(['patchelf', '--print-rpath', str(binary)], text=True).strip()
        assert interpreter == str(loader) and rpath == str(output / 'lib'), name
        resolution = subprocess.check_output([str(loader), '--list', str(binary)],
                                             env=environment, text=True, timeout=10)
        libraries = []
        for line in resolution.splitlines():
            if '=>' in line:
                path = line.split('=>', 1)[1].split()[0]
                assert path.startswith(str(output / 'lib') + '/') and Path(path).is_file(), (name, line)
                libraries.append(Path(path).name)
        assert libraries and 'libc.so.6' in libraries, name
        checks[name] = {'interpreter': interpreter, 'rpath': rpath, 'libraries': sorted(libraries)}
    refusals = {}
    for name in HELPERS:
        # argc != 1 is the first condition of each real C entry gate. It
        # short-circuits before uname, directory, capability and device access.
        result = subprocess.run([str(output / 'bin' / name), 'forbidden-argument'],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                env=environment, timeout=10, close_fds=True)
        assert result.returncode == 1 and not result.stderr, (name, result)
        record = json.loads(result.stdout)
        assert record['gate'] == 'cohort' and record['accepted'] is False, (name, record)
        if name == 'shiba-ufs-image-restore':
            assert record['write_commands'] == 0
        if name == 'shiba-ufs-image-receive':
            assert record['bytes'] == 0 and record['original_published'] == 0 and record['ready_published'] == 0
        refusals[name] = record
    print(json.dumps({'native_relocation_accepted': True, 'system': 'aarch64-linux',
                      'executables': checks, 'safe_entry_refusals': refusals,
                      'scope': 'actual native loader and forbidden-argument entry; no device or packed-image proof'}))


if __name__ == '__main__':
    assert len(sys.argv) == 2
    main(Path(sys.argv[1]))
