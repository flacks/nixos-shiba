"""Exercise exclusions after Kconfig omits invisible requested-n symbols."""
from pathlib import Path
import runpy

path = Path(__file__).resolve().parents[1] / 'pkgs/kernel/verify-watchdog-core-config.py'
assert path.exists(), 'normal watchdog profile exclusion guard is missing'
module = runpy.run_path(str(path))
verify = module['verify']; retired = module['RETIRED']
base = 'CONFIG_WATCHDOG=y\nCONFIG_SHIBA_WDT_CORE_HANDOFF=y\n'
verify(base)
verify(base + ''.join(f'# CONFIG_{name} is not set\n' for name in retired))
verify(base + ''.join(f'CONFIG_{name}=n\n' for name in retired))
count = 0
for name in retired:
    for value in ['y', 'm']:
        try:
            verify(base + f'CONFIG_{name}={value}\n')
        except ValueError:
            count += 1
        else:
            raise AssertionError((name, value))
for name in ['WATCHDOG', 'SHIBA_WDT_CORE_HANDOFF']:
    for value in ['n', 'm', 'absent']:
        candidate = base.replace(f'CONFIG_{name}=y\n', '' if value == 'absent' else f'CONFIG_{name}={value}\n')
        try:
            verify(candidate)
        except ValueError:
            count += 1
        else:
            raise AssertionError((name, value))
print(f'normal watchdog config: absent/explicit-n accepted; {count} active-writer/owner refusal controls passed')
