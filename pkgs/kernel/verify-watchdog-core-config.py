"""Check retired paths that Kconfig omits when their parents are disabled.

The normal strict request verifier still checks every requested setting. This
additional guard accepts n-or-absent only for this explicit exclusion list.
"""
from pathlib import Path
import re
import sys

RETIRED = (
    'SHIBA_BOOT_WDT_HANDOFF', 'SHIBA_ACPM_SNAPSHOT', 'SHIBA_ACPM_INVENTORY',
    'SHIBA_MAILBOX_HANDOFF', 'SHIBA_PMIC_ID', 'SHIBA_PMIC_RAILS_READ',
    'SHIBA_PMIC_LDO19_REWRITE', 'SHIBA_UFS_BLOCK_WRITE_TEST',
)


def verify(text):
    values = dict(re.findall(r'^CONFIG_(\w+)=(.*)$', text, re.M))
    failures = [f'CONFIG_{name} must be y' for name in ('WATCHDOG', 'SHIBA_WDT_CORE_HANDOFF')
                if values.get(name) != 'y']
    failures += [f'CONFIG_{name} must be n-or-absent, got {values[name]}'
                 for name in RETIRED if values.get(name, 'n') != 'n']
    if failures:
        raise ValueError('\n'.join(failures))


if __name__ == '__main__':
    try:
        verify(Path(sys.argv[1]).read_text())
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print(f'Normal watchdog owner enabled; {len(RETIRED)} retired paths are n-or-absent.')
