"""Compile/run the actual RAM receiver against public private-file fixtures."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--openssl-dev', type=Path)
parser.add_argument('--openssl-lib', type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
source = root / 'tools/shiba-ufs-receive-core.c'
assert source.is_file(), 'Missing bounded RAM image receiver'
flags = ['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2',
         '-fsanitize=undefined', '-fno-sanitize-recover=undefined']
if args.openssl_dev:
    flags += ['-I' + str(args.openssl_dev / 'include')]
if args.openssl_lib:
    flags += ['-L' + str(args.openssl_lib / 'lib'),
              '-Wl,-rpath,' + str(args.openssl_lib / 'lib')]
with tempfile.TemporaryDirectory(prefix='shiba-image-receive-') as tmp:
    for name, sources in (
        ('stream', [root / 'tests/ufs-image-receive.c', source]),
        ('assets', [root / 'tests/ufs-image-receive-assets.c']),
        ('eof', [root / 'tests/ufs-image-receive-eof.c']),
    ):
        binary = Path(tmp) / name
        subprocess.run(flags + list(map(str, sources)) + ['-lcrypto', '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True, timeout=30)
