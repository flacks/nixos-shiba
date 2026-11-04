"""Admit only the provisioned-root mode with the qualified system capabilities."""

from pathlib import Path
import importlib.util
import re
import sys


def verify(base, system, text):
    values = {}
    for line in text.splitlines():
        active = re.fullmatch(r'CONFIG_(\w+)=(.*)', line)
        inactive = re.fullmatch(r'# CONFIG_(\w+) is not set', line)
        if active or inactive:
            name, value = active.groups() if active else (inactive[1], 'n')
            if name in values:
                raise ValueError('Repeated CONFIG_' + name)
            values[name] = value
    required = (*base.REQUIRED, *base.SYSTEMD_REQUIRED, *system.SYSTEM_REQUIRED,
                'SHIBA_UFS_ROOT_WRITE', 'EFI', 'DMI', 'SECCOMP_FILTER')
    retired = (*base.RETIRED, 'SHIBA_UFS_READ_ONLY', 'SHIBA_UFS_FILESYSTEM_TEST',
               'SHIBA_UFS_IMAGE_RESTORE_TEST', 'MODULES')
    failures = [f'CONFIG_{name} must be built in' for name in required if values.get(name) != 'y']
    failures += [f'CONFIG_{name} must be n-or-absent' for name in retired if values.get(name, 'n') != 'n']
    if values.get('LOCALVERSION') != '"-shiba-mobile-root1"':
        failures.append('Unexpected persistent-root kernel release suffix')
    if failures:
        raise ValueError('\n'.join(failures))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('usage: verify-profile.py BASE_VALIDATOR SYSTEM_VALIDATOR normalized.config')
    base = load('qualified_ufs_profile', sys.argv[1])
    system = load('qualified_system_profile', sys.argv[2])
    try:
        verify(base, system, Path(sys.argv[3]).read_text())
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print('PASS system capabilities and provisioned-root UFS policy')
