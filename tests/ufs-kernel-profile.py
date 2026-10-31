"""Reject role confusion and guard bypass in normalized UFS debug profiles."""
from pathlib import Path
import runpy

path = Path(__file__).resolve().parents[1] / 'pkgs/kernel/verify-ufs-profile.py'
assert path.is_file(), 'Missing UFS kernel profile guard'
verify = runpy.run_path(str(path))['verify']
shared = ('SHIBA_UFS_TEST_SUPPORTED', 'SHIBA_UFS_HANDOFF', 'SHIBA_WDT_CORE_HANDOFF',
          'WATCHDOG', 'SCSI_UFSHCD', 'SCSI_UFS_EXYNOS', 'PHY_SAMSUNG_UFS', 'BLK_DEV_SD',
          'FILE_LOCKING', 'BLK_DEV_DM', 'DM_CRYPT', 'EXT4_FS', 'TMPFS', 'USB_CONFIGFS_RNDIS')
retired = ('SHIBA_UFS_PREFIX_WRITE_TEST', 'SHIBA_UFS_BLOCK_WRITE_TEST',
           'SHIBA_BOOT_WDT_HANDOFF', 'SCSI_UFS_CRYPTO', 'SCSI_UFS_BSG', 'BLK_DEV_BSG', 'CHR_DEV_SG')
base = ''.join(f'CONFIG_{name}=y\n' for name in shared)
cases = 0
for profile, suffix, selected, other, ro in (
    ('filesystem', '-shiba-ufs-fs1', 'SHIBA_UFS_FILESYSTEM_TEST', 'SHIBA_UFS_IMAGE_RESTORE_TEST', 'n'),
    ('restore', '-shiba-ufs-restore1', 'SHIBA_UFS_IMAGE_RESTORE_TEST', 'SHIBA_UFS_FILESYSTEM_TEST', 'y'),
):
    text = base + f'CONFIG_LOCALVERSION="{suffix}"\nCONFIG_SHIBA_UFS_READ_ONLY={ro}\nCONFIG_{selected}=y\n'
    verify(profile, text); cases += 1
    verify(profile, text + ''.join(f'# CONFIG_{name} is not set\n' for name in (*retired, other))); cases += 1
    verify(profile, text + ''.join(f'CONFIG_{name}=n\n' for name in (*retired, other))); cases += 1
    bad = [
        text.replace(f'CONFIG_{selected}=y\n', ''),
        text.replace(f'CONFIG_{selected}=y', f'CONFIG_{selected}=m'),
        text.replace(f'CONFIG_SHIBA_UFS_READ_ONLY={ro}', f'CONFIG_SHIBA_UFS_READ_ONLY={"y" if ro == "n" else "n"}'),
        text.replace(f'CONFIG_LOCALVERSION="{suffix}"', 'CONFIG_LOCALVERSION="-wrong"'),
        text + f'# CONFIG_{selected} is not set\n',
    ]
    for name in ('SHIBA_UFS_TEST_SUPPORTED', 'SHIBA_UFS_HANDOFF', 'FILE_LOCKING', 'SCSI_UFSHCD'):
        for value in ('n', 'm', 'absent'):
            bad.append(text.replace(f'CONFIG_{name}=y\n', '' if value == 'absent' else f'CONFIG_{name}={value}\n'))
    for name in (*retired, other):
        for value in ('y', 'm'):
            bad.append(text + f'CONFIG_{name}={value}\n')
    for candidate in bad:
        try:
            verify(profile, candidate)
        except ValueError:
            cases += 1
        else:
            raise AssertionError((profile, candidate))
try:
    verify('unknown', base)
except ValueError:
    cases += 1
else:
    raise AssertionError('Unknown profile accepted')
print(f'actual UFS profile verifier:{cases} role/guard/config controls passed; modeled configs, not normalization')
