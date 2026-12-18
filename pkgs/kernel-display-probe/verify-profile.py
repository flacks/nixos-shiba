"""Admit the display probe only as an addition to the qualified root role."""

from pathlib import Path
import re
import sys


def verify(root, text, *, console=False, handheld=False):
    console = console or handheld
    values = {}
    allowed_repeats = {'DRM', 'SYSFB_SIMPLEFB', 'FONT_8x16', 'VT'}
    repeated = {}
    for line in text.splitlines():
        active = re.fullmatch(r'CONFIG_(\w+)=(.*)', line)
        inactive = re.fullmatch(r'# CONFIG_(\w+) is not set', line)
        if active or inactive:
            name, value = active.groups() if active else (inactive[1], 'n')
            if name in values:
                # The console seed intentionally reasserts DRM after the root
                # profile excluded it; Kconfig resolves it to one final value.
                if console and name in allowed_repeats and value == 'y' and name not in repeated:
                    repeated[name] = value
                    continue
                raise ValueError('Repeated CONFIG_' + name)
            values[name] = value
    values.update(repeated)
    root_required = (
        *root.base.REQUIRED,
        *root.base.SYSTEMD_REQUIRED,
        *root.system.SYSTEM_REQUIRED,
        'SHIBA_UFS_ROOT_WRITE', 'EFI', 'DMI', 'SECCOMP_FILTER',
    )
    required = (
        *root_required,
        *(
            ('DRM', 'DRM_SIMPLEDRM', 'DRM_FBDEV_EMULATION', 'SYSFB',
             'SYSFB_SIMPLEFB', 'FRAMEBUFFER_CONSOLE', 'VT', 'VT_CONSOLE',
             'I2C', 'I2C_EXYNOS5', 'SHIBA_PERIC1_INHERITED_CLOCKS',
             'SHIBA_HSI2C11_ADAPTER', 'SHIBA_HSI2C11_TRANSFERS',
             'SHIBA_HSI2C11_REPEATER_READ', 'SPI', 'SPI_MASTER',
             'SPI_S3C64XX', 'SHIBA_SPI_ADAPTER', 'INPUT_TOUCHSCREEN',
             *(('INPUT_EVDEV', 'TOUCHSCREEN_GOODIX_BERLIN_CORE',
                'TOUCHSCREEN_GOODIX_BERLIN_SPI', 'I2C_SHIBA_ACPM',
                'EXYNOS_ACPM_PROTOCOL', 'EXYNOS_MBOX', 'MFD_SEC_ACPM',
                'REGULATOR_S2MPG14', 'SHIBA_DISPLAY_TRIGGER_UNMASK',
                'BACKLIGHT_CLASS_DEVICE', 'SHIBA_DSIM_BRIGHTNESS')
               if handheld else ('TOUCHSCREEN_S6SY761',)))
            if console else ('SHIBA_DISPLAY_HANDOFF_PROBE',)
        ),
    )
    retired = (
        *root.base.RETIRED,
        'SHIBA_UFS_READ_ONLY', 'SHIBA_UFS_FILESYSTEM_TEST',
        'SHIBA_UFS_IMAGE_RESTORE_TEST', 'MODULES',
        *(('TOUCHSCREEN_S6SY761', 'SHIBA_TOUCH_PROBE', 'PM_SLEEP')
          if handheld else ()),
    )
    failures = [f'CONFIG_{name} must be built in'
                for name in required if values.get(name) != 'y']
    failures += [f'CONFIG_{name} must be n-or-absent'
                 for name in retired if values.get(name, 'n') != 'n']
    if values.get('LOCALVERSION') != '"-shiba-mobile-root1"':
        failures.append('Unexpected persistent-root kernel release suffix')
    if failures:
        raise ValueError('\n'.join(failures))


def load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == '__main__':
    console = '--console' in sys.argv
    handheld = '--handheld' in sys.argv
    if handheld:
        sys.argv.remove('--handheld')
    if console:
        sys.argv.remove('--console')
    if len(sys.argv) != 5:
        raise SystemExit(
            'usage: verify-profile.py BASE_VALIDATOR SYSTEM_VALIDATOR '
            'ROOT_VALIDATOR normalized.config'
        )
    base = load('qualified_ufs_profile', sys.argv[1])
    system = load('qualified_system_profile', sys.argv[2])
    root = load('qualified_root_profile', sys.argv[3])
    root.base = base
    root.system = system
    try:
        verify(root, Path(sys.argv[4]).read_text(), console=console, handheld=handheld)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print('PASS qualified root role plus ' +
          ('touch, console and backlight' if handheld else
           'simple-framebuffer console' if console else 'read-only display handoff probe'))
