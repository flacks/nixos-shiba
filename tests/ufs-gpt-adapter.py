"""Exercise actual completion/asset adapters; no device descriptors are opened."""

import argparse
from pathlib import Path
import resource
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--openssl-dev', type=Path, required=True)
parser.add_argument('--openssl-lib', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
assert (root / 'tools/shiba-ufs-gpt.c').exists(), 'The fixed-cohort GPT worker adapter is missing'
with tempfile.TemporaryDirectory(prefix='shiba-gpt-adapter-') as temporary:
    home = Path(temporary)
    flags = ['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
             '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
             '-I' + str(args.openssl_dev / 'include')]
    libraries = ['-L' + str(args.openssl_lib / 'lib'),
                 '-Wl,-rpath,' + str(args.openssl_lib / 'lib'), '-lcrypto']
    output = home / 'adapter'
    subprocess.run(flags + [str(root / 'tests/ufs-gpt-adapter.c')] + libraries + ['-o', str(output)],
                   check=True, timeout=30)
    subprocess.run([str(output)], check=True, timeout=20)
    production = home / 'worker'
    subprocess.run(flags + [str(root / 'tools/shiba-ufs-gpt.c')] + libraries + ['-o', str(production)],
                   check=True, timeout=30)
    for extra in ([], ['/dev/sda']):
        result = subprocess.run([str(production), *extra], capture_output=True, text=True, timeout=5)
        assert result.returncode == 1 and '"gate":"cohort"' in result.stdout, result
print('Production adapter: completion, bounded records, private RAM assets and host refusal passed.')
