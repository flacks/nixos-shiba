"""Fail closed on role confusion in the two bounded UFS debug kernels."""
from pathlib import Path
import re
import sys

REQUIRED = (
    'SHIBA_UFS_TEST_SUPPORTED', 'SHIBA_UFS_HANDOFF', 'SHIBA_WDT_CORE_HANDOFF',
    'WATCHDOG', 'SCSI_UFSHCD', 'SCSI_UFS_EXYNOS', 'PHY_SAMSUNG_UFS', 'BLK_DEV_SD',
    'FILE_LOCKING', 'BLK_DEV_DM', 'DM_CRYPT', 'EXT4_FS', 'TMPFS', 'USB_CONFIGFS_RNDIS',
)
RETIRED = (
    'SHIBA_UFS_PREFIX_WRITE_TEST', 'SHIBA_UFS_BLOCK_WRITE_TEST',
    'SHIBA_BOOT_WDT_HANDOFF', 'SCSI_UFS_CRYPTO', 'SCSI_UFS_BSG', 'BLK_DEV_BSG', 'CHR_DEV_SG',
)
PROFILES = {
    'filesystem': ('SHIBA_UFS_FILESYSTEM_TEST', 'SHIBA_UFS_IMAGE_RESTORE_TEST', 'n', '-shiba-ufs-fs1'),
    'restore': ('SHIBA_UFS_IMAGE_RESTORE_TEST', 'SHIBA_UFS_FILESYSTEM_TEST', 'y', '-shiba-ufs-restore1'),
}


def verify(profile, text):
    if profile not in PROFILES:
        raise ValueError(f'Unknown UFS profile: {profile}')
    values = {}
    for line in text.splitlines():
        active = re.fullmatch(r'CONFIG_(\w+)=(.*)', line)
        inactive = re.fullmatch(r'# CONFIG_(\w+) is not set', line)
        if not (active or inactive):
            continue
        name, value = active.groups() if active else (inactive[1], 'n')
        if name in values:
            raise ValueError(f'Repeated CONFIG_{name}')
        values[name] = value
    selected, other, ro, suffix = PROFILES[profile]
    failures = [f'CONFIG_{name} must be built in' for name in (*REQUIRED, selected)
                if values.get(name) != 'y']
    if values.get('SHIBA_UFS_READ_ONLY', 'n') != ro:
        failures.append(f'CONFIG_SHIBA_UFS_READ_ONLY must be {ro}')
    if values.get('LOCALVERSION') != f'"{suffix}"':
        failures.append(f'CONFIG_LOCALVERSION must be "{suffix}"')
    failures += [f'CONFIG_{name} must be n-or-absent' for name in (*RETIRED, other)
                 if values.get(name, 'n') != 'n']
    if failures:
        raise ValueError('\n'.join(failures))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: verify-ufs-profile.py filesystem|restore normalized.config')
    try:
        verify(sys.argv[1], Path(sys.argv[2]).read_text())
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print(f'Bounded UFS {sys.argv[1]} profile and inactive paths verified.')
