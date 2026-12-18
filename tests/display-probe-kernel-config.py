"""Prove the display probe profile extends, never weakens, the root guard."""

from pathlib import Path
import importlib.util
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DisplayProbeConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load('base', ROOT / 'pkgs/kernel/verify-ufs-profile.py')
        cls.system = load('system', ROOT / 'pkgs/kernel-system/verify-profile.py')
        cls.root = load('root', ROOT / 'pkgs/kernel-root/verify-profile.py')
        cls.current = load(
            'display', ROOT / 'pkgs/kernel-display-probe/verify-profile.py'
        )
        cls.root.base = cls.base
        cls.root.system = cls.system
        cls.text = (
            ROOT / 'pkgs/kernel-display-probe/normalized.config'
        ).read_text()

    def edited(self, name, value):
        pattern = rf'^(?:CONFIG_{name}=.*|# CONFIG_{name} is not set)$'
        replacement = '' if value is None else f'CONFIG_{name}={value}'
        text, count = re.subn(pattern, replacement, self.text, flags=re.M)
        self.assertLessEqual(count, 1)
        return text if count else text + replacement + '\n'

    def test_actual_root_profile_plus_probe_is_admitted(self):
        self.current.verify(self.root, self.text)

    def test_probe_switch_is_required(self):
        for value in (None, 'n', 'm'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.current.verify(self.root, self.edited(
                    'SHIBA_DISPLAY_HANDOFF_PROBE', value
                ))

    def test_root_guard_cannot_be_weakened(self):
        for name in ('SHIBA_UFS_ROOT_WRITE', 'DM_CRYPT', 'USB_CONFIGFS_RNDIS'):
            with self.subTest(symbol=name), self.assertRaises(ValueError):
                self.current.verify(self.root, self.edited(name, 'n'))

    def test_config_file_requests_exactly_the_probe(self):
        requests = [
            line for line in (
                ROOT / 'pkgs/kernel-display-probe/config'
            ).read_text().splitlines()
            if line.startswith('CONFIG_') or line.startswith('# CONFIG_')
        ]
        self.assertEqual(requests, ['CONFIG_SHIBA_DISPLAY_HANDOFF_PROBE=y'])

    def test_console_profile_requests_the_trigger_unmask(self):
        requests = [
            line for line in (
                ROOT / 'pkgs/kernel-display-console/config'
            ).read_text().splitlines()
            if line.startswith('CONFIG_') or line.startswith('# CONFIG_')
        ]
        self.assertIn('CONFIG_DRM=y', requests)
        self.assertIn('CONFIG_DRM_SIMPLEDRM=y', requests)
        self.assertIn('CONFIG_FRAMEBUFFER_CONSOLE=y', requests)
        self.assertIn('CONFIG_VT=y', requests)
        self.assertIn('CONFIG_SHIBA_DISPLAY_HANDOFF_PROBE=y', requests)
        self.assertIn('CONFIG_SHIBA_DISPLAY_TRIGGER_UNMASK=y', requests)
        self.assertNotIn('CONFIG_FB=y', requests)

    def test_console_profile_enables_only_the_qualified_i2c_path(self):
        requests = [
            line for line in (
                ROOT / 'pkgs/kernel-display-console/config'
            ).read_text().splitlines()
            if line.startswith('CONFIG_') or line.startswith('# CONFIG_')
        ]
        for name in ('I2C', 'I2C_EXYNOS5', 'SHIBA_PERIC1_INHERITED_CLOCKS',
                     'SHIBA_HSI2C11_ADAPTER', 'SHIBA_HSI2C11_TRANSFERS',
                     'SHIBA_HSI2C11_REPEATER_READ'):
            self.assertIn(f'CONFIG_{name}=y', requests)
        # No user-space access, client binding or scan capability.
        self.assertNotIn('CONFIG_I2C_CHARDEV=y', requests)
        self.assertNotIn('CONFIG_SHIBA_HSI2C11_ID_READ=y', requests)

    def test_console_profile_enables_the_spi_touch_path(self):
        requests = [
            line for line in (
                ROOT / 'pkgs/kernel-display-console/config'
            ).read_text().splitlines()
            if line.startswith('CONFIG_') or line.startswith('# CONFIG_')
        ]
        for name in ('SPI', 'SPI_MASTER', 'SPI_S3C64XX', 'SHIBA_SPI_ADAPTER',
                     'INPUT_TOUCHSCREEN', 'TOUCHSCREEN_S6SY761'):
            self.assertIn(f'CONFIG_{name}=y', requests)

    def test_console_profile_requires_the_spi_touch_path(self):
        for name in ('SPI', 'SPI_S3C64XX', 'SHIBA_SPI_ADAPTER',
                     'TOUCHSCREEN_S6SY761'):
            with self.subTest(symbol=name), self.assertRaises(ValueError):
                self.current.verify(
                    self.root, self.edited(name, 'n'), console=True
                )

    def test_console_profile_requires_the_i2c_path(self):
        for name in ('I2C', 'I2C_EXYNOS5', 'SHIBA_HSI2C11_ADAPTER'):
            with self.subTest(symbol=name), self.assertRaises(ValueError):
                self.current.verify(
                    self.root, self.edited(name, 'n'), console=True
                )

    def test_handheld_requires_real_input_display_and_storage_guards(self):
        seed = (ROOT / "pkgs/kernel-handheld/config").read_text()
        self.current.verify(self.root, seed, handheld=True)
        for name in ("INPUT_EVDEV", "TOUCHSCREEN_GOODIX_BERLIN_CORE",
                     "TOUCHSCREEN_GOODIX_BERLIN_SPI", "SHIBA_SPI_ADAPTER",
                     "REGULATOR_S2MPG14", "I2C_SHIBA_ACPM", "EXYNOS_MBOX",
                     "MFD_SEC_ACPM", "EXYNOS_ACPM_PROTOCOL", "SHIBA_UFS_ROOT_WRITE",
                     "BACKLIGHT_CLASS_DEVICE", "SHIBA_DSIM_BRIGHTNESS",
                     "SHIBA_DISPLAY_TRIGGER_UNMASK", "DM_CRYPT", "USB_CONFIGFS_RNDIS"):
            with self.subTest(symbol=name), self.assertRaises(ValueError):
                self.current.verify(self.root, seed.replace(f"CONFIG_{name}=y\n", ""), handheld=True)
        for name in ("SHIBA_TOUCH_PROBE", "TOUCHSCREEN_S6SY761", "SHIBA_UFS_READ_ONLY",
                     "MODULES", "SHIBA_UFS_FILESYSTEM_TEST", "PM_SLEEP"):
            altered = seed.replace(f"# CONFIG_{name} is not set\n", "")
            with self.subTest(symbol=name), self.assertRaises(ValueError):
                self.current.verify(self.root, altered + f"CONFIG_{name}=y\n", handheld=True)

    def test_normalized_config_is_the_root_profile_plus_the_probe(self):
        root = (ROOT / 'pkgs/kernel-root/normalized.config').read_text()
        normalized = (
            ROOT / 'pkgs/kernel-display-probe/normalized.config'
        ).read_text()
        marker = 'CONFIG_SHIBA_DISPLAY_HANDOFF_PROBE=y\n'
        self.assertEqual(normalized.replace(marker, ''), root)
        self.assertEqual(normalized.count(marker), 1)


if __name__ == '__main__':
    unittest.main()
