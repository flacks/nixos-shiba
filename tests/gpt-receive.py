"""Compile real C and exercise synthetic RAM delivery; never opens a device."""
import argparse
import json
from pathlib import Path
import resource
import re
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--openssl-dev', type=Path, required=True)
parser.add_argument('--openssl-lib', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
assert (root / 'tools/shiba-gpt-receive.c').is_file(), 'The fixed private GPT receiver is missing'
worker = (root / 'tools/shiba-ufs-gpt.c').read_text()
bindings = re.findall(r'gpt_parse_sha\("([0-9a-f]{64})", (?:primary_sha|backup_sha)\)', worker)
assert len(bindings) == 2, 'The accepted worker digest bindings moved'
with tempfile.TemporaryDirectory(prefix='shiba-gpt-receive-build-') as temporary:
    flags = ['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
             '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
             '-I' + str(args.openssl_dev / 'include')]
    libraries = ['-L' + str(args.openssl_lib / 'lib'),
                 '-Wl,-rpath,' + str(args.openssl_lib / 'lib'), '-lcrypto']
    for source, name in (('tests/gpt-receive.c', 'adapter'),
                         ('tests/gpt-receive-deadline.c', 'deadline'),
                         ('tools/shiba-gpt-receive.c', 'receiver')):
        output = Path(temporary) / name
        subprocess.run(flags + [str(root / source)] + libraries + ['-o', str(output)], check=True, timeout=30)
        if name == 'adapter':
            with tempfile.TemporaryDirectory(prefix='shiba-gpt-receive-fixtures-', dir='/dev/shm') as fixture:
                subprocess.run([str(output), fixture, *bindings], check=True, timeout=10)
        elif name == 'deadline':
            subprocess.run([str(output)], check=True, timeout=5)
        else:
            result = subprocess.run([str(output), 'forbidden-argument'], stdin=subprocess.DEVNULL,
                                    capture_output=True, text=True, timeout=5)
            record = json.loads(result.stdout)
            assert result.returncode == 1 and not result.stderr
            assert record['gate'] == 'cohort' and record['bytes'] == 0 and record['published'] == 0
            assert record['accepted'] is False
print('GPT receiver production entry refuses arguments before asset access.')
