"""Exercise actual task flow with private sparse files and real host helpers."""

from pathlib import Path
import argparse
import importlib
import json
import runpy
import subprocess
import sys
import tempfile
import unittest

parser = argparse.ArgumentParser(add_help=False)
parser.add_argument('--ruby', required=True)
parser.add_argument('--tools', required=True)
arguments, remaining = parser.parse_known_args()
sys.argv = [sys.argv[0], *remaining]
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / 'modules/stage-1/tasks/shiba-physical-root-task.rb'
sys.path.insert(0, str(ROOT / 'tools'))


class PhysicalRootTaskTests(unittest.TestCase):
    def test_real_helpers_verify_before_grant_and_retire_on_refusal(self):
        self.assertIn('def run()', TASK.read_text(), 'Physical-root execution is missing')
        captured = runpy.run_path(str(ROOT / 'tests/storage-gpt-captured.py'))['CapturedFormatTests']()
        primary, backup = captured.copies()
        original_primary, original_backup = primary, backup
        fixture = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())
        primary, backup, unused = importlib.import_module('shiba_storage_expand').propose_expansion(
            primary, backup, fixture['inventory'], fixture['assessment'], 32,
            'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        digest = importlib.import_module('shiba_physical_root_layout').layout_fingerprint(primary, backup)
        with tempfile.TemporaryDirectory(prefix='shiba-root-task-input-') as temporary:
            home = Path(temporary)
            (home / 'primary').write_bytes(primary)
            (home / 'backup').write_bytes(backup)
            (home / 'original-primary').write_bytes(original_primary)
            (home / 'original-backup').write_bytes(original_backup)
            legacy = '7.3.0-rc7-shiba-mobile-root1'
            stable = '7.3.11-shiba-mobile-root1'
            source = TASK.read_text()
            self.assertEqual(source.count(legacy), 1)
            updated = home / 'stable-task.rb'
            updated.write_text(source.replace(legacy, stable))
            cases = [(TASK, mode, legacy, legacy) for mode in
                     ('bad-digest', 'changed-copy', 'wrong-device', 'existing-directory',
                      'hash-failed', 'hash-timeout', 'old-layout')]
            for task, expected, other in ((TASK, legacy, stable), (updated, stable, legacy)):
                # A matching policy and uname must still fail against the other task.
                cases.extend(((task, 'valid', expected, expected),
                              (task, 'wrong-release', expected, other),
                              (task, 'wrong-policy', other, other)))
            for task, mode, policy, running in cases:
                with self.subTest(mode=mode, task=task.name):
                    prefix = 'original-' if mode == 'old-layout' else ''
                    command = [arguments.ruby, str(ROOT / 'tests/physical-root-task.rb'), str(task),
                        mode, str(home / (prefix + 'primary')), str(home / (prefix + 'backup')),
                        digest, arguments.tools, policy, running]
                    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    record = json.loads(result.stdout)
                    self.assertTrue(record['accepted'])
                    self.assertTrue(record['workers_retired'])


if __name__ == '__main__':
    unittest.main()
