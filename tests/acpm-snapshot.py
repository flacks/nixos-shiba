#!/usr/bin/env python3
"""Execute the actual bounded ACPM diagnostic with modeled DT, MMIO and logs."""
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
import tempfile

path = Path(sys.argv[1]) / 'drivers/soc/samsung/shiba-acpm-snapshot.c'
if not path.exists():
    raise SystemExit('Missing ACPM snapshot diagnostic (initial feature RED)')
source = '\n'.join(line for line in path.read_text().splitlines()
                   if not line.startswith('#include'))
fixture = Path(__file__).with_suffix('.c').read_text()
body = fixture.replace('/* ACTUAL DIAGNOSTIC */', source)
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='shiba-acpm-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
