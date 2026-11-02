"""Actual profile verifier over config models; native normalization is separate."""
from pathlib import Path
import json
import runpy

root=Path(__file__).resolve().parents[1]
verify=runpy.run_path(str(root/'pkgs/kernel/verify-ufs-profile.py'))['verify']
systemd=('DEVTMPFS','CGROUPS','INOTIFY_USER','SIGNALFD','TIMERFD','EPOLL','NET','SYSFS','PROC_FS',
         'FHANDLE','CRYPTO_USER_API_HASH','CRYPTO_HMAC','CRYPTO_SHA256','DMIID','AUTOFS_FS',
         'TMPFS_POSIX_ACL','TMPFS_XATTR','SECCOMP')
shared=('SHIBA_UFS_TEST_SUPPORTED','SHIBA_UFS_HANDOFF','SHIBA_WDT_CORE_HANDOFF','WATCHDOG',
        'SCSI_UFSHCD','SCSI_UFS_EXYNOS','PHY_SAMSUNG_UFS','BLK_DEV_SD','FILE_LOCKING',
        'BLK_DEV_DM','DM_CRYPT','EXT4_FS','TMPFS','USB_CONFIGFS_RNDIS','SHIBA_UFS_READ_ONLY')
required=tuple(dict.fromkeys((*shared,*systemd,'EFI','DMI','SECCOMP_FILTER')))
base=''.join(f'CONFIG_{name}=y\n' for name in required)+'CONFIG_LOCALVERSION="-shiba-stage2-ro1"\n'
verify('stage2-readonly',base)
checks=1
def refused(text):
    global checks
    try:verify('stage2-readonly',text)
    except ValueError:checks+=1;return
    raise AssertionError('Incomplete or write-capable stage2 profile accepted')
for name in required:
    for value in ('n','m',None):
        refused(base.replace(f'CONFIG_{name}=y\n','' if value is None else f'CONFIG_{name}={value}\n'))
for name in ('SHIBA_UFS_PREFIX_WRITE_TEST','SHIBA_UFS_BLOCK_WRITE_TEST','SHIBA_UFS_FILESYSTEM_TEST',
             'SHIBA_UFS_IMAGE_RESTORE_TEST','SHIBA_BOOT_WDT_HANDOFF','SCSI_UFS_CRYPTO',
             'SCSI_UFS_BSG','BLK_DEV_BSG','CHR_DEV_SG'):
    for value in ('y','m'):refused(base+f'CONFIG_{name}={value}\n')
refused(base.replace('-shiba-stage2-ro1','-shiba-ufs-restore1'))
refused(base+'CONFIG_CGROUPS=y\n')
print(json.dumps({'passed':True,'controls':checks,'scope':'actual profile verifier; config models, not ARM normalization or systemd runtime'}))
