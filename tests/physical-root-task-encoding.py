"""Compare the actual Ruby task's canonical bytes with the host layout codec."""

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
arguments, remaining = parser.parse_known_args()
sys.argv = [sys.argv[0], *remaining]
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / 'modules/stage-1/tasks/shiba-physical-root-task.rb'
sys.path.insert(0, str(ROOT / 'tools'))


class TaskEncodingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not TASK.is_file():
            raise AssertionError('The physical-root task encoding is missing')
        cls.codec = importlib.import_module('shiba_physical_root_layout')
        captured = runpy.run_path(str(ROOT / 'tests/storage-gpt-captured.py'))['CapturedFormatTests']()
        primary, backup = captured.copies()
        fixture = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())
        expansion = importlib.import_module('shiba_storage_expand')
        cls.primary, cls.backup, unused = expansion.propose_expansion(primary, backup,
            fixture['inventory'], fixture['assessment'], 32, 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')

    def execute(self, primary, backup, utf8=False):
        with tempfile.TemporaryDirectory(prefix='shiba-root-task-encoding-') as temporary:
            home = Path(temporary)
            (home / 'primary').write_bytes(primary)
            (home / 'backup').write_bytes(backup)
            script = '''module Tasks; end
class SingletonTask; end
load ARGV.shift
primary = File.binread(ARGV.shift)
backup = File.binread(ARGV.shift)
if ARGV.shift == 'utf8'
  primary.force_encoding('UTF-8')
  backup.force_encoding('UTF-8')
end
STDOUT.binmode
STDOUT.write(Tasks::ShibaPhysicalRoot.canonical_metadata(primary, backup))
'''
            return subprocess.run([arguments.ruby, '-e', script, str(TASK), str(home / 'primary'),
                str(home / 'backup'), 'utf8' if utf8 else 'binary'], capture_output=True, timeout=10)

    def test_actual_task_matches_host_bytes_independent_of_ruby_encoding(self):
        expected = self.codec.canonical_metadata(self.primary, self.backup)
        for utf8 in (False, True):
            with self.subTest(utf8=utf8):
                result = self.execute(self.primary, self.backup, utf8)
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                self.assertEqual(result.stdout, expected)

    def test_actual_task_refuses_incomplete_snapshots_before_output(self):
        for primary, backup in [(self.primary[:-1], self.backup),
                                (self.primary, self.backup + b'\0')]:
            with self.subTest(primary_bytes=len(primary), backup_bytes=len(backup)):
                result = self.execute(primary, backup)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b'')


if __name__ == '__main__':
    unittest.main()
