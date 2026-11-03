"""Validate system capabilities while retaining the qualified physical UFS guard."""
from pathlib import Path
import importlib.util
import re
import sys


SYSTEM_REQUIRED = (
    'SYSCTL', 'POSIX_TIMERS', 'NAMESPACES', 'NET_NS', 'IPV6', 'RD_XZ',
    'NETFILTER', 'NF_CONNTRACK', 'NF_TABLES', 'NF_TABLES_INET',
    'NF_TABLES_IPV4', 'NF_TABLES_IPV6', 'NFT_CT', 'NETFILTER_XTABLES',
    'NFT_COMPAT', 'NETFILTER_XT_MATCH_CONNTRACK', 'NETFILTER_XT_MATCH_PKTTYPE',
)


def verify(base, text):
    values = {}
    for line in text.splitlines():
        active = re.fullmatch(r'CONFIG_(\w+)=(.*)', line)
        inactive = re.fullmatch(r'# CONFIG_(\w+) is not set', line)
        if active or inactive:
            name, value = active.groups() if active else (inactive[1], 'n')
            if name in values:
                raise ValueError('Repeated CONFIG_' + name)
            values[name] = value
    required = (*base.REQUIRED, *base.SYSTEMD_REQUIRED, *SYSTEM_REQUIRED,
                'SHIBA_UFS_READ_ONLY', 'EFI', 'DMI', 'SECCOMP_FILTER')
    retired = (*base.RETIRED, 'SHIBA_UFS_FILESYSTEM_TEST',
               'SHIBA_UFS_IMAGE_RESTORE_TEST', 'MODULES')
    failures = [f'CONFIG_{name} must be built in' for name in required if values.get(name) != 'y']
    failures += [f'CONFIG_{name} must be n-or-absent' for name in retired if values.get(name, 'n') != 'n']
    if values.get('LOCALVERSION') != '"-shiba-mobile-ro1"':
        failures.append('Unexpected read-only system kernel release suffix')
    if failures:
        raise ValueError('\n'.join(failures))


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[2] != 'system-readonly':
        raise SystemExit('usage: verify-profile.py BASE_VALIDATOR system-readonly normalized.config')
    spec = importlib.util.spec_from_file_location('qualified_ufs_profile', sys.argv[1])
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    try:
        verify(base, Path(sys.argv[3]).read_text())
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print('PASS system capabilities and physical UFS read-only guard')
