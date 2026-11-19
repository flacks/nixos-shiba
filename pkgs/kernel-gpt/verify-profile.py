"""Validate either bounded GPT order with the qualified debug capabilities."""

import argparse
from pathlib import Path
import re
import runpy


def verify(base_required, base_retired, text, *, header_first=False, primary_header_pilot=False):
    if primary_header_pilot and not header_first:
        raise ValueError('The primary header pilot requires the header-first profile')
    values = {}
    for line in text.splitlines():
        active = re.fullmatch(r'CONFIG_(\w+)=(.*)', line)
        inactive = re.fullmatch(r'# CONFIG_(\w+) is not set', line)
        if active or inactive:
            name, value = active.groups() if active else (inactive[1], 'n')
            if name in values:
                raise ValueError('Repeated CONFIG_' + name)
            values[name] = value
    required = (*base_required, 'SHIBA_UFS_READ_ONLY', 'SHIBA_UFS_GPT_TEST')
    retired = (*base_retired, 'SHIBA_UFS_FILESYSTEM_TEST', 'SHIBA_UFS_IMAGE_RESTORE_TEST',
               'SHIBA_UFS_ROOT_WRITE', 'SHIBA_UFS_GPT_REPAIR_TEST', 'SHIBA_UFS_GPT_ROLLBACK_TEST',
               'MODULES')
    suffix = 'original1'
    if header_first:
        required += ('SHIBA_UFS_GPT_HEADER_FIRST',)
        suffix = 'header-first1'
    else:
        retired += ('SHIBA_UFS_GPT_HEADER_FIRST',)
    if primary_header_pilot:
        required += ('SHIBA_UFS_GPT_PRIMARY_HEADER_PILOT',)
        retired += ('BLK_DEV_LOOP',)
        suffix = 'primary-header-pilot1'
    else:
        retired += ('SHIBA_UFS_GPT_PRIMARY_HEADER_PILOT',)
    failures = [f'CONFIG_{name} must be built in' for name in required if values.get(name) != 'y']
    failures += [f'CONFIG_{name} must be n-or-absent' for name in retired if values.get(name, 'n') != 'n']
    if values.get('LOCALVERSION') != f'"-shiba-gpt-{suffix}"':
        failures.append('Unexpected GPT kernel release suffix')
    if failures:
        raise ValueError('\n'.join(failures))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base_validator', type=Path)
    parser.add_argument('config', type=Path)
    parser.add_argument('--header-first', action='store_true')
    parser.add_argument('--primary-header-pilot', action='store_true')
    args = parser.parse_args()
    base = runpy.run_path(str(args.base_validator))
    try:
        verify(base['REQUIRED'], base['RETIRED'], args.config.read_text(), header_first=args.header_first,
               primary_header_pilot=args.primary_header_pilot)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    order = 'primary header pilot' if args.primary_header_pilot else 'header-first' if args.header_first else 'original'
    print(f'PASS {order} GPT profile, read-only disks and inactive competing write modes')
