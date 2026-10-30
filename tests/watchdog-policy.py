"""Actual SoC Kconfig coexistence; external prerequisites use qualified77 config."""
from pathlib import Path
import json
import re
import sys
import tempfile
import kconfiglib

kernel, native_config = map(Path, sys.argv[1:])
text = (kernel / 'drivers/soc/samsung/Kconfig').read_text()
text += '\n' + (kernel / 'drivers/clk/samsung/Kconfig').read_text()
native = native_config.read_text()
values = dict(re.findall(r'^CONFIG_(\w+)=(.*)$', native, re.M))
core = 'SHIBA_WDT_CORE_HANDOFF'
names = ['SHIBA_BOOT_WDT_HANDOFF', 'SHIBA_BOOT_WDT_HANDOFF_SECONDS', core,
         'SHIBA_USB_HANDOFF', 'SHIBA_UFS_TEST_SUPPORTED', 'SHIBA_UFS_HANDOFF',
         'SHIBA_UFS_READ_ONLY', 'SHIBA_UFS_PREFIX_WRITE_TEST', 'SHIBA_UFS_BLOCK_WRITE_TEST']
names += ['SHIBA_INHERITED_CLOCKS', 'SHIBA_PERIC1_INHERITED_CLOCKS']
positions = list(re.finditer(r'^config (\w+)\n', text, re.M))
blocks = {m.group(1): text[m.start():positions[n + 1].start() if n + 1 < len(positions) else len(text)]
          for n, m in enumerate(positions)}
body = '\n'.join(blocks[name].split('\n\thelp', 1)[0] for name in names if name in blocks)
directives = '\n'.join(line for line in body.splitlines() if line.strip().startswith(('depends on ', 'select ')))
external = (set(re.findall(r'\b[A-Z][A-Z0-9_]+\b', directives)) | {'WATCHDOG', 'S3C2410_WATCHDOG'}) - set(names)
tristates = {'S3C2410_WATCHDOG', 'SCSI_UFSHCD', 'SCSI_UFS_EXYNOS', 'PHY_SAMSUNG_UFS',
             'BLK_DEV_SD', 'PINCTRL_EXYNOS', 'REGULATOR_FIXED_VOLTAGE', 'CHR_DEV_SG'}
stub = 'mainmenu "Shiba actual watchdog/USB/UFS coexistence"\n'
for name in sorted(external):
    kind = 'int' if name == 'WATCHDOG_OPEN_TIMEOUT' else 'tristate' if name in tristates else 'bool'
    value = {'WATCHDOG_HANDLE_BOOT_ENABLED': 'y', 'WATCHDOG_NOWAYOUT': 'y',
             'WATCHDOG_OPEN_TIMEOUT': '120'}.get(name, values.get(name, 'n'))
    assert kind == 'int' or value in ('y', 'm', 'n'), (name, value)
    stub += f'config {name}\n\t{kind} "{name}"\n\tdefault {value}\n'
    if name == 'MODULES': stub += '\toption modules\n'

results = []
cases = [('legacy', 'n', 'n', 'y', 'n', True), ('core', 'y', 'y', 'n', 'y', True),
         ('no-owner', 'n', 'n', 'n', 'n', False), ('core-no-driver', 'y', 'n', 'n', 'y', False),
         ('core-no-watchdog', 'n', 'y', 'n', 'y', False), ('core-retires-legacy', 'y', 'y', 'y', 'y', True)]
cases += [('core-no-preopen-handler', 'y', 'y', 'n', 'y', False),
          ('core-infinite-preopen', 'y', 'y', 'n', 'y', False),
          ('core-without-nowayout', 'y', 'y', 'n', 'y', False)]
with tempfile.TemporaryDirectory(prefix='shiba-watchdog-policy-') as folder:
    source = Path(folder) / 'Kconfig'; source.write_text(stub + body)
    for label, watchdog, driver, legacy, requested_core, enabled in cases:
        for mode in ['SHIBA_UFS_READ_ONLY', 'SHIBA_UFS_BLOCK_WRITE_TEST']:
            config = kconfiglib.Kconfig(str(source), warn_to_stderr=False)
            overrides = {'core-no-preopen-handler': ('WATCHDOG_HANDLE_BOOT_ENABLED', 'n'),
                         'core-infinite-preopen': ('WATCHDOG_OPEN_TIMEOUT', '0'),
                         'core-without-nowayout': ('WATCHDOG_NOWAYOUT', 'n')}
            if label in overrides:
                name, value = overrides[label]
                if name in config.syms: config.syms[name].set_value(value)
            for name, value in [('WATCHDOG', watchdog), ('S3C2410_WATCHDOG', driver),
                                ('SHIBA_BOOT_WDT_HANDOFF', legacy), (core, requested_core),
                                ('SHIBA_USB_HANDOFF', 'y'), (mode, 'y')]:
                if name in config.syms: config.syms[name].set_value(value)
            state = {name: config.syms[name].str_value if name in config.syms else 'missing'
                     for name in ['WATCHDOG', 'S3C2410_WATCHDOG', 'SHIBA_BOOT_WDT_HANDOFF', core,
                                  'SHIBA_USB_HANDOFF', 'SHIBA_UFS_TEST_SUPPORTED', 'SHIBA_UFS_HANDOFF', mode]}
            state['SHIBA_INHERITED_CLOCKS'] = config.syms['SHIBA_INHERITED_CLOCKS'].str_value
            expected = 'y' if enabled else 'n'
            assert all(state[name] == expected for name in ['SHIBA_USB_HANDOFF', 'SHIBA_UFS_TEST_SUPPORTED',
                                                           'SHIBA_UFS_HANDOFF', mode]), (label, mode, state)
            if label.startswith('core') and enabled:
                assert state[core] == 'y' and state['SHIBA_BOOT_WDT_HANDOFF'] == 'n', (label, state)
                assert state['SHIBA_INHERITED_CLOCKS'] == 'y', (label, state)
            if label == 'legacy': assert state['SHIBA_BOOT_WDT_HANDOFF'] == 'y', state
            results.append({'case': label, 'mode': mode, 'resolved': state})
print(json.dumps({'cases': results, 'scope': 'actual selected SoC Kconfig; external driver prerequisites modeled; no build/device proof'}, indent=2))
