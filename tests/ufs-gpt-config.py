"""Reject mixed write modes and capability loss before a native GPT build."""

from pathlib import Path
import runpy

root = Path(__file__).resolve().parents[1]
path = root / 'pkgs/kernel-gpt/verify-profile.py'
assert path.is_file(), 'The isolated GPT kernel profile validator is missing'
base = runpy.run_path(str(root / 'pkgs/kernel/verify-ufs-profile.py'))
verify = runpy.run_path(str(path))['verify']
required = (*base['REQUIRED'], 'SHIBA_UFS_GPT_TEST', 'SHIBA_UFS_READ_ONLY')
retired = (*base['RETIRED'], 'SHIBA_UFS_FILESYSTEM_TEST', 'SHIBA_UFS_IMAGE_RESTORE_TEST',
           'SHIBA_UFS_ROOT_WRITE', 'SHIBA_UFS_GPT_REPAIR_TEST', 'SHIBA_UFS_GPT_ROLLBACK_TEST',
           'SHIBA_UFS_GPT_HEADER_FIRST', 'MODULES')
good = ''.join(f'CONFIG_{name}=y\n' for name in required) + 'CONFIG_LOCALVERSION="-shiba-gpt-original1"\n'
verify(base['REQUIRED'], base['RETIRED'], good)
cases = 1
bad = []
for name in required:
    for value in ('n', 'm', 'absent'):
        bad.append(good.replace(f'CONFIG_{name}=y\n', '' if value == 'absent' else f'CONFIG_{name}={value}\n'))
for name in retired:
    for value in ('y', 'm'):
        bad.append(good + f'CONFIG_{name}={value}\n')
bad.extend([good + 'CONFIG_SHIBA_UFS_GPT_TEST=y\n',
            good + '# CONFIG_SHIBA_UFS_GPT_TEST is not set\n',
            good.replace('-shiba-gpt-original1', '-shiba-ufs-restore1')])
for text in bad:
    try:
        verify(base['REQUIRED'], base['RETIRED'], text)
    except ValueError:
        cases += 1
    else:
        raise AssertionError('The validator accepted a lost capability or mixed write mode')

header_first = good.replace('-shiba-gpt-original1', '-shiba-gpt-header-first1')
switch = 'CONFIG_SHIBA_UFS_GPT_HEADER_FIRST=y\n'
verify(base['REQUIRED'], base['RETIRED'], header_first + switch, header_first=True)
cases += 1
for text in (header_first, header_first + switch.replace('=y', '=m'), good + switch,
             header_first + switch + 'CONFIG_SHIBA_UFS_GPT_ROLLBACK_TEST=y\n'):
    try:
        verify(base['REQUIRED'], base['RETIRED'], text, header_first=True)
    except ValueError:
        cases += 1
    else:
        raise AssertionError('The validator accepted the wrong header-first configuration')
print(f'GPT profile: {cases} capability, role and duplicate controls passed.')
