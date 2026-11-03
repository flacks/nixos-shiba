"""Exercise the system profile's config-admission boundary without a device."""
from pathlib import Path
import importlib.util
import re


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


base = load('base_profile', ROOT / 'pkgs/kernel/verify-ufs-profile.py')
current = load('system_profile', ROOT / 'pkgs/kernel-system/verify-profile.py')
text = (ROOT / 'pkgs/kernel-system/normalized.config').read_text()
current.verify(base, text)
cases = {
    'writable-physical-ufs': ('SHIBA_UFS_READ_ONLY', 'n'),
    'restore-path-enabled': ('SHIBA_UFS_IMAGE_RESTORE_TEST', 'y'),
    'filesystem-test-enabled': ('SHIBA_UFS_FILESYSTEM_TEST', 'y'),
    'bsg-bypass-enabled': ('BLK_DEV_BSG', 'y'),
    'modules-enabled': ('MODULES', 'y'),
    'boot-id-missing': ('SYSCTL', 'n'),
    'openssh-login-timer-missing': ('POSIX_TIMERS', 'n'),
    'xz-missing': ('RD_XZ', 'n'),
    'firewall-compat-missing': ('NFT_COMPAT', 'n'),
}
for name, (symbol, value) in cases.items():
    pattern = rf'^(?:CONFIG_{symbol}=.*|# CONFIG_{symbol} is not set)$'
    edited, count = re.subn(pattern, 'CONFIG_' + symbol + '=' + value, text, flags=re.MULTILINE)
    if count == 0:
        # Hidden inactive roles can be absent from an allnoconfig result.
        edited = text + '\nCONFIG_' + symbol + '=' + value + '\n'
    elif count != 1:
        raise RuntimeError('Control changed repeated settings: ' + name)
    try:
        current.verify(base, edited)
    except ValueError:
        pass
    else:
        raise RuntimeError('Invalid system profile accepted: ' + name)
print('PASS actual normalized system profile and nine guard/capability refusals')
