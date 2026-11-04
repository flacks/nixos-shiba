"""Validate the writable-root config role without normalizing or booting it."""

from pathlib import Path
import importlib.util
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class RootConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / 'pkgs/kernel-root/verify-profile.py'
        if not path.is_file():
            raise AssertionError('The persistent root needs a separate kernel role validator')
        cls.base = load('base_ufs', ROOT / 'pkgs/kernel/verify-ufs-profile.py')
        cls.system = load('system_ufs', ROOT / 'pkgs/kernel-system/verify-profile.py')
        cls.current = load('root_ufs', path)
        text = (ROOT / 'pkgs/kernel-system/normalized.config').read_text()
        text = text.replace('CONFIG_SHIBA_UFS_READ_ONLY=y', '# CONFIG_SHIBA_UFS_READ_ONLY is not set')
        cls.text = text.replace('-shiba-mobile-ro1', '-shiba-mobile-root1') + '\nCONFIG_SHIBA_UFS_ROOT_WRITE=y\n'

    def edited(self, name, value):
        pattern = rf'^(?:CONFIG_{name}=.*|# CONFIG_{name} is not set)$'
        replacement = '' if value is None else f'CONFIG_{name}={value}'
        text, count = re.subn(pattern, replacement, self.text, flags=re.M)
        self.assertLessEqual(count, 1)
        return text if count else text + replacement + '\n'

    def test_separate_root_mode_keeps_the_system_capabilities(self):
        self.current.verify(self.base, self.system, self.text)

    def test_the_committed_native_config_has_the_root_role(self):
        path = ROOT / 'pkgs/kernel-root/normalized.config'
        self.assertTrue(path.is_file(), 'The native normalized root config is missing')
        self.current.verify(self.base, self.system, path.read_text())

    def test_guard_handoffs_and_system_capabilities_are_required(self):
        required = (*self.base.REQUIRED, *self.base.SYSTEMD_REQUIRED,
                    *self.system.SYSTEM_REQUIRED, 'SHIBA_UFS_ROOT_WRITE', 'EFI', 'DMI', 'SECCOMP_FILTER')
        for name in required:
            for value in (None, 'n', 'm'):
                with self.subTest(symbol=name, value=value), self.assertRaises(ValueError):
                    self.current.verify(self.base, self.system, self.edited(name, value))

    def test_read_only_fixture_and_passthrough_modes_cannot_mix_with_root(self):
        retired = (*self.base.RETIRED, 'SHIBA_UFS_READ_ONLY', 'SHIBA_UFS_FILESYSTEM_TEST',
                   'SHIBA_UFS_IMAGE_RESTORE_TEST', 'MODULES')
        for name in retired:
            for value in ('y', 'm'):
                with self.subTest(symbol=name, value=value), self.assertRaises(ValueError):
                    self.current.verify(self.base, self.system, self.edited(name, value))

    def test_duplicate_roles_and_wrong_release_are_refused(self):
        for text in (self.text + 'CONFIG_SHIBA_UFS_ROOT_WRITE=y\n',
                     self.text + '# CONFIG_SHIBA_UFS_ROOT_WRITE is not set\n',
                     self.text.replace('-shiba-mobile-root1', '-shiba-mobile-ro1')):
            with self.subTest(text=text[-100:]), self.assertRaises(ValueError):
                self.current.verify(self.base, self.system, text)


if __name__ == '__main__':
    unittest.main()
