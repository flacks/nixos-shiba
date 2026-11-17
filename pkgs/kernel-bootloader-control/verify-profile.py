"""Admit checked selector control with all physical UFS write paths disabled."""
from pathlib import Path
import re
import argparse

REQUIRED = (
    'ARM64', 'ARM64_4K_PAGES', 'ARCH_EXYNOS', 'SMP',
    'SHIBA_USB_HANDOFF', 'SHIBA_UFS_TEST_SUPPORTED', 'SHIBA_UFS_HANDOFF', 'SHIBA_UFS_READ_ONLY',
    'SHIBA_WDT_CORE_HANDOFF', 'SHIBA_WDT_DIAGNOSTICS', 'WATCHDOG', 'S3C2410_WATCHDOG',
    'WATCHDOG_NOWAYOUT', 'WATCHDOG_HANDLE_BOOT_ENABLED', 'WATCHDOG_SYSFS', 'EXYNOS_PMU',
    'MFD_SYSCON', 'POWER_RESET', 'ARM_PSCI_FW', 'BLOCK',
    'SCSI', 'BLK_DEV_SD', 'SCSI_UFSHCD', 'SCSI_UFSHCD_PLATFORM',
    'SCSI_UFS_EXYNOS', 'PHY_SAMSUNG_UFS', 'PARTITION_ADVANCED', 'EFI_PARTITION',
    'USB', 'USB_GADGET', 'USB_DWC3', 'USB_DWC3_GADGET',
    'USB_DWC3_EXYNOS', 'USB_CONFIGFS', 'USB_CONFIGFS_RNDIS', 'PHY_EXYNOS5_USBDRD',
    'PHY_SNPS_EUSB2', 'CONFIGFS_FS', 'DEVTMPFS', 'PROC_FS',
    'SYSFS', 'TMPFS', 'SHMEM', 'TTY',
    'UNIX98_PTYS', 'BINFMT_ELF', 'BINFMT_SCRIPT', 'MULTIUSER',
    'NET', 'INET', 'UNIX', 'SERIAL_SAMSUNG',
    'SERIAL_SAMSUNG_CONSOLE', 'SERIAL_EARLYCON', 'IKCONFIG', 'IKCONFIG_PROC',
    'SHIBA_BOOTLOADER_SELECTOR_TEST',
)

RETIRED = (
    'SHIBA_UFS_GPT_TEST', 'SHIBA_UFS_GPT_REPAIR_TEST', 'SHIBA_UFS_ROOT_WRITE', 'SHIBA_UFS_PREFIX_WRITE_TEST',
    'SHIBA_UFS_BLOCK_WRITE_TEST', 'SHIBA_UFS_FILESYSTEM_TEST', 'SHIBA_UFS_IMAGE_RESTORE_TEST', 'MODULES',
    'LOCALVERSION_AUTO', 'DEVMEM', 'CHR_DEV_SG', 'BLK_DEV_BSG',
    'SCSI_UFS_BSG', 'SCSI_UFS_CRYPTO', 'BLK_INLINE_ENCRYPTION', 'BLK_DEV_LOOP',
    'BLK_DEV_DM', 'DM_CRYPT', 'MD', 'EXT4_FS',
    'NVMEM_REBOOT_MODE', 'POWER_RESET_SYSCON', 'POWER_RESET_SYSCON_POWEROFF', 'POWER_RESET_EXYNOS',
    'SHIBA_BOOT_WDT_HANDOFF', 'SHIBA_BOOT_WDT_DIAGNOSTICS', 'CPU_IDLE', 'HOTPLUG_CPU',
    'PM_SLEEP', 'SUSPEND', 'I2C', 'MAILBOX',
    'DRM', 'TYPEC', 'USB_ROLE_SWITCH', 'REBOOT_MODE',
    'SYSCON_REBOOT_MODE',
)


def verify(text, *, default_off=False):
    values = {}
    for line in text.splitlines():
        active = re.fullmatch(r'CONFIG_(\w+)=(.*)', line)
        inactive = re.fullmatch(r'# CONFIG_(\w+) is not set', line)
        if active or inactive:
            name, value = active.groups() if active else (inactive[1], 'n')
            if name in values:
                raise ValueError('Repeated CONFIG_' + name)
            values[name] = value
    failures = [f'CONFIG_{name} must be built in' for name in REQUIRED
                if name != 'SHIBA_BOOTLOADER_SELECTOR_TEST' and values.get(name) != 'y']
    selector = 'n' if default_off else 'y'
    if values.get('SHIBA_BOOTLOADER_SELECTOR_TEST') != selector:
        failures.append('CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST must be ' + selector)
    failures += [f'CONFIG_{name} must be n-or-absent' for name in RETIRED if values.get(name, 'n') != 'n']
    failures += [f'CONFIG_{name} must be n-or-absent' for name, value in values.items()
                 if name.startswith('POWER_RESET_') and value != 'n']
    for name, expected in (('LOCALVERSION', '"-shiba-bootloader-control1"'),
                           ('WATCHDOG_OPEN_TIMEOUT', '120'), ('NR_CPUS', '9')):
        if values.get(name) != expected:
            failures.append(f'CONFIG_{name} must be {expected}')
    if failures:
        raise ValueError('\n'.join(failures))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--default-off', action='store_true')
    parser.add_argument('config', type=Path)
    args = parser.parse_args()
    try:
        verify(args.config.read_text(), default_off=args.default_off)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    mode = 'default-off' if args.default_off else 'enabled'
    print('PASS checked selector profile (' + mode + '); physical UFS read-only, generic mode writers disabled')
