#!/usr/bin/env python3
"""Compile pinned reference vendor functions inside a host boundary model."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('evidence', type=Path, help='stage48 directory with vendor-soc and vendor-aoc')
parser.add_argument('--output-dir', type=Path, required=True)
args = parser.parse_args()
# Hashes pin the actual source we inspected, not the installed Android binary.
sources = {
    'copy': ('vendor-soc/drivers/soc/google/acpm/acpm.c',
             'e392ff1e2b35bc0b6eec8646ff7a65776f6bdba91ac261f794590aa551dc6a06'),
    'ipc': ('vendor-soc/drivers/soc/google/acpm/acpm_ipc.c',
            '1e53055ab2e8132510e767990ea7740b8323dd3ed17899c91c5429f954045eba'),
    'slc': ('vendor-soc/drivers/soc/google/pt/slc_acpm.c',
            'c7a258536bce833b96fe517e7e58c5afeee8ee3e8d17fe36a3957bbb7684c1fd'),
    'aoc': ('vendor-aoc/aoc_v1.c',
            '8810d68acf999faeb3221829f5e0b50d6e668e508919f1b03e20594b01199134'),
}
texts = {}
for key, (name, digest) in sources.items():
    data = (args.evidence / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f'source identity mismatch: {name}')
    texts[key] = data.decode()


def extract(source, name):
    match = re.search(r'^(?:static )?void\s*\*?\s*' + name + r'\([^;]*?\)\n\{', source, re.M)
    if not match:
        raise SystemExit(f'missing function: {name}')
    end = source.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


functions = '\n\n'.join(extract(texts[key], name) for key, name in (
    ('copy', 'memcpy_align_4'), ('ipc', 'dequeue_policy'),
    ('ipc', 'acpm_error_log_ipc_callback'), ('aoc', 'acpm_aoc_reset_callback'),
    ('slc', 'slc_acpm_ipc_callback')))
body = Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL FUNCTIONS */', functions)
args.output_dir.mkdir(parents=True, exist_ok=False)
source = args.output_dir / 'actual.c'
binary = args.output_dir / 'actual'
source.write_text(body)
# Two exceptions for unchanged reference code: unused callback payload arguments
# and memcpy_align_4's signed loop counter against unsigned n.
subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                '-Wno-unused-parameter', '-Wno-sign-compare',
                '-fsanitize=undefined', '-fno-sanitize-recover=all',
                str(source), '-o', str(binary)], check=True)
subprocess.run([str(binary)], check=True)
