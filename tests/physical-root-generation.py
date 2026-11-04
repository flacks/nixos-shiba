"""Check physical-root handoff with real mounted-generation path resolution."""

from pathlib import Path
import argparse
import subprocess
import sys
import unittest

parser = argparse.ArgumentParser(add_help=False)
parser.add_argument('--ruby', required=True)
parser.add_argument('--mobile-source', required=True)
arguments, remaining = parser.parse_known_args()
sys.argv = [sys.argv[0], *remaining]
ROOT = Path(__file__).resolve().parents[1]


class PhysicalRootGenerationTests(unittest.TestCase):
    def test_real_generation_resolution_and_device_refusal(self):
        for mode in ['valid', 'unverified', 'linear-mapper', 'wrong-mapper', 'wrong-slave',
                     'extra-slave', 'wrong-mount-device', 'read-only-mount', 'wrong-filesystem',
                     'writable-init', 'nonexecutable-init', 'writable-marker', 'valid-high-minor',
                     'wrong-partition-node', 'wrong-label', 'bad-partition-number']:
            with self.subTest(mode=mode):
                command = [arguments.ruby, str(ROOT / 'tests/physical-root-generation.rb'),
                    str(ROOT / 'modules/stage-1/tasks/shiba-physical-root-task.rb'),
                    str(Path(arguments.mobile_source) / 'boot/init/tasks/switch_root.rb'), mode]
                result = subprocess.run(command, capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('PASS physical-root generation ' + mode, result.stdout)


if __name__ == '__main__':
    unittest.main()
