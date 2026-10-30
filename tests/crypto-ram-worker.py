"""The public worker entry point refuses arguments and other trial modes."""
from pathlib import Path
import os
import shutil
import subprocess

worker = Path(__file__).resolve().parents[1] / 'tools/crypto-ram-worker.sh'
assert worker.is_file(), 'RAM crypto worker is missing'

for args, trial, expected, gate in [
    (['/dev/sda'], 'mainline-ram-crypto-80', 64, 'arguments'),
    (['--target', '/dev/loop1'], 'mainline-ram-crypto-80', 64, 'arguments'),
    ([], 'mainline-ufs-read-only-71', 78, 'trial'),
    ([], '', 78, 'trial'),
]:
    result = subprocess.run([shutil.which('sh'), str(worker), *args],
                            env={**os.environ, 'SHIBA_DEBUG_TRIAL': trial},
                            capture_output=True, text=True, timeout=5)
    assert result.returncode == expected, (args, result)
    assert f'gate={gate}' in result.stderr, result
    assert 'not found' not in result.stderr and not result.stdout, result
print('RAM crypto worker: four entry-point refusal cases passed')
