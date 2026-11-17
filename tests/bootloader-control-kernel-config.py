"""Pure control-profile mutations; native Kconfig normalization is separate."""
import argparse
import hashlib
import inspect
import json
from pathlib import Path
import runpy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--legacy-red', action='store_true')
    parser.add_argument('--default-off-case', action='store_true')
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    profile = root / 'pkgs/kernel-bootloader-control'
    record = {'kind': 'shiba-bootloader-control-profile-host-v1', 'passed': False, 'controls': 0,
              'native_normalization': False, 'kernel_builds': 0, 'device_actions': 0}
    paths = [Path(__file__)]
    try:
        if args.legacy_red:
            old = root / 'pkgs/kernel-bootloader'
            paths += [old / 'verify-profile.py', old / 'config']
            verify = runpy.run_path(str(old / 'verify-profile.py'))['verify']
            verify((old / 'config').read_text())
            try:
                verify((old / 'config').read_text())
            except ValueError:
                pass
            else:
                raise AssertionError('Requested-reboot profile admits absence of the checked selector control')
        else:
            paths += [profile / 'verify-profile.py', profile / 'config']
            assert paths[-2].is_file() and paths[-1].is_file(), 'Separate checked selector profile is absent'
            module = runpy.run_path(str(profile / 'verify-profile.py'))
            verify = module['verify']
            requested = (profile / 'config').read_text()
            verify(requested)
            record['controls'] += 1
            assert requested.count('CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST=y\n') == 1
            without = requested.replace('CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST=y\n', '')
            try: verify(without)
            except ValueError: record['controls'] += 1
            else: raise AssertionError('Missing checked selector was admitted')
            if args.default_off_case:
                off = requested.replace('CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST=y\n',
                                        '# CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST is not set\n')
                options = {'default_off': True} if 'default_off' in inspect.signature(verify).parameters else {}
                verify(off, **options)
                record['controls'] += 1
            else:
                def changed(text, name, value):
                    lines = [line for line in text.splitlines() if not line.startswith('CONFIG_' + name + '=')
                             and line != '# CONFIG_' + name + ' is not set']
                    if value != 'absent':
                        lines.append('# CONFIG_' + name + ' is not set' if value == 'n' else 'CONFIG_' + name + '=' + value)
                    return '\n'.join(lines) + '\n'
                def rejected(text, **options):
                    try: verify(text, **options)
                    except ValueError: record['controls'] += 1
                    else: raise AssertionError('Lost dependency, mixed writer or duplicate setting admitted')
                required, retired = set(module['REQUIRED']), set(module['RETIRED'])
                assert {'SHIBA_BOOTLOADER_SELECTOR_TEST', 'EXYNOS_PMU', 'MFD_SYSCON', 'POWER_RESET',
                        'SHIBA_USB_HANDOFF', 'SHIBA_UFS_READ_ONLY', 'SHIBA_WDT_CORE_HANDOFF',
                        'WATCHDOG', 'WATCHDOG_NOWAYOUT', 'ARM_PSCI_FW'} <= required
                assert {'REBOOT_MODE', 'SYSCON_REBOOT_MODE', 'NVMEM_REBOOT_MODE', 'DEVMEM',
                        'MODULES', 'BLK_DEV_LOOP', 'CHR_DEV_SG', 'SCSI_UFS_BSG', 'BLK_DEV_DM',
                        'SHIBA_UFS_GPT_TEST', 'SHIBA_UFS_GPT_REPAIR_TEST', 'SHIBA_UFS_ROOT_WRITE',
                        'SHIBA_UFS_PREFIX_WRITE_TEST', 'SHIBA_UFS_BLOCK_WRITE_TEST',
                        'SHIBA_UFS_FILESYSTEM_TEST', 'SHIBA_UFS_IMAGE_RESTORE_TEST'} <= retired
                for name in sorted(required):
                    for value in ('n', 'm', 'absent'):
                        rejected(changed(requested, name, value))
                for name in sorted(retired):
                    without = changed(requested, name, 'absent')
                    verify(without); record['controls'] += 1
                    for value in ('y', 'm'):
                        rejected(changed(without, name, value))
                for name, value in (('LOCALVERSION', '"-shiba-bootloader1"'),
                                    ('WATCHDOG_OPEN_TIMEOUT', '0'), ('NR_CPUS', '1')):
                    rejected(changed(requested, name, value))
                rejected(requested + 'CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST=y\n')
                rejected(requested + '# CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST is not set\n')
                for value in ('y', 'm'):
                    rejected(requested + 'CONFIG_POWER_RESET_UNEXPECTED=' + value + '\n')
                off = changed(requested, 'SHIBA_BOOTLOADER_SELECTOR_TEST', 'n')
                verify(off, default_off=True); record['controls'] += 1
                for value in ('y', 'm', 'absent'):
                    rejected(changed(off, 'SHIBA_BOOTLOADER_SELECTOR_TEST', value), default_off=True)
                rejected(changed(off, 'SYSCON_REBOOT_MODE', 'y'), default_off=True)
                rejected(changed(off, 'SHIBA_UFS_READ_ONLY', 'n'), default_off=True)
        record['passed'] = True
    except (AssertionError, ValueError) as error:
        record['failure'] = str(error)
    record['source_files'] = {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                              for path in paths if path.is_file()}
    if args.evidence:
        with args.evidence.open('x') as stream:
            json.dump(record, stream, indent=2, sort_keys=True); stream.write('\n')
    print(json.dumps(record, sort_keys=True))
    return 0 if record['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
