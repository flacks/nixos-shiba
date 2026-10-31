"""Actual fixed entry with identity/path/core adapters; no device is available."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--openssl-dev', type=Path)
parser.add_argument('--openssl-lib', type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
entry = root / 'tools/shiba-ufs-image-receive.c'
assert entry.is_file(), 'Missing fixed RAM receiver entry'
flags = ['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2']
if args.openssl_dev:
    flags += ['-I' + str(args.openssl_dev / 'include')]
if args.openssl_lib:
    flags += ['-L' + str(args.openssl_lib / 'lib'),
              '-Wl,-rpath,' + str(args.openssl_lib / 'lib')]
with tempfile.TemporaryDirectory(prefix='shiba-receive-entry-') as tmp:
    binary = Path(tmp) / 'entry'
    subprocess.run(flags + ['-fsanitize=undefined', '-fno-sanitize-recover=undefined',
                           str(root / 'tests/ufs-image-receive-entry.c'), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, timeout=10)
    production = Path(tmp) / 'receiver'
    subprocess.run(flags + [str(entry), str(root / 'tools/shiba-ufs-receive-core.c'),
                           '-lcrypto', '-o', str(production)], check=True)
    for extra in ([], ['/dev/sda']):
        r = subprocess.run([str(production), *extra], env={}, capture_output=True, text=True)
        assert r.returncode == 1 and '"gate":"cohort"' in r.stdout, r
