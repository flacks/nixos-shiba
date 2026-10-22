"""Reject Kconfig dependency resolution that loses requested bootstrap features."""
import re
import sys
from pathlib import Path


def settings(path):
    values = {}
    for line in Path(path).read_text().splitlines():
        if match := re.fullmatch(r'(CONFIG_\w+)=(.*)', line):
            values[match[1]] = match[2]
        elif match := re.fullmatch(r'# (CONFIG_\w+) is not set', line):
            values[match[1]] = 'n'
    return values


requested, actual = map(settings, sys.argv[1:])
failures = [f'{key}: requested {value}, resolved {actual.get(key, "absent")}'
            for key, value in requested.items() if actual.get(key) != value]
if failures:
    raise SystemExit('\n'.join(failures))
print(f'All {len(requested)} requested bootstrap settings survived Kconfig.')
