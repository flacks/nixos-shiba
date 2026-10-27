#!/usr/bin/env python3
"""Exercise retained APM provider exclusions with the real native ARM64 Kconfig engine."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('seed', type=Path)
p.add_argument('--output-dir', required=True, type=Path)
args = p.parse_args()
flags = shlex.split(os.environ.get('makeFlags', ''))
if 'ARCH=arm64' not in flags:
    p.error('Run inside the native ARM64 kernel derivation with its makeFlags')
args.output_dir.mkdir(parents=True, exist_ok=False)
seed = args.seed.read_text()
common = dict(CONFIG_ARM64='y', CONFIG_ARCH_EXYNOS='y', CONFIG_OF='y',
              CONFIG_COMMON_CLK='y', CONFIG_SMP='y', CONFIG_PM='y', CONFIG_PM_GENERIC_DOMAINS='y')
cases = [('valid', 'n','n','n','y'), ('cpu-idle', 'y','n','n','n'),
         ('hotplug', 'n','y','n','n'), ('both', 'y','y','n','n'),
         ('sleep', 'n','y','y','n')]
# PM_SLEEP_SMP selects HOTPLUG_CPU, so the SMP sleep case expects both enabled.
results = []
for name, idle, hotplug, sleep, provider in cases:
    requested = dict(common, CONFIG_CPU_IDLE=idle, CONFIG_HOTPLUG_CPU=hotplug,
                     CONFIG_SUSPEND=sleep, CONFIG_HIBERNATION='n',
                     CONFIG_SHIBA_APM_CLOCK_SNAPSHOT='n', CONFIG_SHIBA_APM_BOOT_CLOCK='n',
                     CONFIG_SHIBA_APM_MAILBOX_CLOCK='y')
    lines = [line for line in seed.splitlines() if not any(
        line.startswith(key+'=') or line == '# '+key+' is not set' for key in requested)]
    lines += [key+'='+value if value != 'n' else '# '+key+' is not set'
              for key,value in requested.items()]
    config = args.output_dir / (name + '.requested')
    config.write_text('\n'.join(lines)+'\n')
    log = args.output_dir / (name + '.log')
    with log.open('w') as f:
        subprocess.run(['make', *flags, 'KCONFIG_ALLCONFIG='+str(config), 'allnoconfig'],
                       stdout=f, stderr=subprocess.STDOUT, check=True)
        before = Path('.config').read_bytes()
        subprocess.run(['make', *flags, 'olddefconfig'], stdout=f, stderr=subprocess.STDOUT, check=True)
    assert Path('.config').read_bytes() == before, 'Normalization changed '+name
    (args.output_dir / (name+'.config')).write_bytes(before)
    values = {}
    for line in before.decode().splitlines():
        match = re.fullmatch(r'(CONFIG_\w+)=(.*)', line)
        if match:
            values[match[1]] = match[2]
    expected = dict(common, CONFIG_CPU_IDLE=idle, CONFIG_HOTPLUG_CPU=hotplug,
                    CONFIG_SUSPEND=sleep, CONFIG_PM_SLEEP=sleep,
                    CONFIG_SHIBA_APM_CLOCK_SNAPSHOT='n', CONFIG_SHIBA_APM_BOOT_CLOCK='n',
                    CONFIG_SHIBA_APM_MAILBOX_CLOCK=provider)
    actual = {key: values.get(key, 'n') for key in expected}
    result = dict(case=name, expected=expected, actual=actual, passed=actual == expected)
    results.append(result)
    print(json.dumps(result), flush=True)
    (args.output_dir / 'result.json').write_text(json.dumps(results,indent=2)+'\n')
    assert result['passed'], 'Kconfig provider exclusion failed: '+name
print('Five native ARM64 APM configuration cases passed.', flush=True)
