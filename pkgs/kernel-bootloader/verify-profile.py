"""Admit only requested warm reboot observation with physical UFS read-only."""
from pathlib import Path
import re
import sys

REQUIRED = (
    "ARM64", "ARM64_4K_PAGES", "ARCH_EXYNOS", "SMP",
    "SHIBA_USB_HANDOFF", "SHIBA_UFS_TEST_SUPPORTED", "SHIBA_UFS_HANDOFF",
    "SHIBA_UFS_READ_ONLY", "SHIBA_WDT_CORE_HANDOFF", "SHIBA_WDT_DIAGNOSTICS",
    "WATCHDOG", "S3C2410_WATCHDOG", "WATCHDOG_NOWAYOUT",
    "WATCHDOG_HANDLE_BOOT_ENABLED", "WATCHDOG_SYSFS",
    "EXYNOS_PMU", "MFD_SYSCON", "POWER_RESET", "REBOOT_MODE", "SYSCON_REBOOT_MODE",
    "ARM_PSCI_FW", "BLOCK", "SCSI", "BLK_DEV_SD", "SCSI_UFSHCD",
    "SCSI_UFSHCD_PLATFORM", "SCSI_UFS_EXYNOS", "PHY_SAMSUNG_UFS",
    "PARTITION_ADVANCED", "EFI_PARTITION", "USB", "USB_GADGET", "USB_DWC3",
    "USB_DWC3_GADGET", "USB_DWC3_EXYNOS", "USB_CONFIGFS", "USB_CONFIGFS_RNDIS",
    "PHY_EXYNOS5_USBDRD", "PHY_SNPS_EUSB2", "CONFIGFS_FS", "DEVTMPFS",
    "PROC_FS", "SYSFS", "TMPFS", "SHMEM", "TTY", "UNIX98_PTYS",
    "BINFMT_ELF", "BINFMT_SCRIPT", "MULTIUSER", "NET", "INET", "UNIX",
    "SERIAL_SAMSUNG", "SERIAL_SAMSUNG_CONSOLE", "SERIAL_EARLYCON",
    "IKCONFIG", "IKCONFIG_PROC",
)
RETIRED = (
    "SHIBA_UFS_GPT_TEST", "SHIBA_UFS_GPT_REPAIR_TEST", "SHIBA_UFS_ROOT_WRITE",
    "SHIBA_UFS_PREFIX_WRITE_TEST", "SHIBA_UFS_BLOCK_WRITE_TEST",
    "SHIBA_UFS_FILESYSTEM_TEST", "SHIBA_UFS_IMAGE_RESTORE_TEST",
    "MODULES", "LOCALVERSION_AUTO", "DEVMEM", "CHR_DEV_SG", "BLK_DEV_BSG",
    "SCSI_UFS_BSG", "SCSI_UFS_CRYPTO", "BLK_INLINE_ENCRYPTION", "BLK_DEV_LOOP",
    "BLK_DEV_DM", "DM_CRYPT", "MD", "EXT4_FS", "NVMEM_REBOOT_MODE",
    "POWER_RESET_SYSCON", "POWER_RESET_SYSCON_POWEROFF", "POWER_RESET_EXYNOS",
    "SHIBA_BOOT_WDT_HANDOFF", "SHIBA_BOOT_WDT_DIAGNOSTICS",
    "CPU_IDLE", "HOTPLUG_CPU", "PM_SLEEP", "SUSPEND", "I2C", "MAILBOX",
    "DRM", "TYPEC", "USB_ROLE_SWITCH",
)


def verify(text):
    values = {}
    for line in text.splitlines():
        active = re.fullmatch(r"CONFIG_(\w+)=(.*)", line)
        inactive = re.fullmatch(r"# CONFIG_(\w+) is not set", line)
        if active or inactive:
            name, value = active.groups() if active else (inactive[1], "n")
            if name in values:
                raise ValueError("Repeated CONFIG_" + name)
            values[name] = value
    failures = [f"CONFIG_{name} must be built in" for name in REQUIRED if values.get(name) != "y"]
    failures += [f"CONFIG_{name} must be n-or-absent" for name in RETIRED
                 if values.get(name, "n") != "n"]
    # The selector driver is not another reset implementation.
    failures += [f"CONFIG_{name} must be n-or-absent" for name, value in values.items()
                 if name.startswith("POWER_RESET_") and value != "n"]
    for name, expected in (
        ("LOCALVERSION", '"-shiba-bootloader1"'),
        ("WATCHDOG_OPEN_TIMEOUT", "120"),
        ("NR_CPUS", "9"),
    ):
        if values.get(name) != expected:
            failures.append(f"CONFIG_{name} must be {expected}")
    if failures:
        raise ValueError("\n".join(failures))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify-profile.py normalized.config")
    try:
        verify(Path(sys.argv[1]).read_text())
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print("PASS bootloader selector profile; physical UFS read-only, grants/loop/raw SCSI disabled")
