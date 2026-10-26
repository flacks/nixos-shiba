#!/usr/bin/env python3
"""Exercise real ACPM discovery/transfer C, including the Shiba table fixture."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
fixture = json.loads((here / 'fixtures/shiba-acpm-descriptors.json').read_text())
words = fixture['descriptor_words']
assert len(words) == 16 and all(len(row) == 18 for row in words)
table = 'static const u32 captured[16][18] = {\n' + ''.join(
    '    {' + ', '.join(f'0x{word:08x}U' for word in row) + '},\n'
    for row in words) + '};\n'
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with tempfile.TemporaryDirectory(prefix='acpm-policy-cases-') as tmp:
    cases = Path(tmp) / 'cases.c'
    cases.write_text((here / 'acpm-channel-policy.c').read_text().replace('/* CAPTURED TABLE */', table))
    for name, runner, extra in [
        ('discovery', 'acpm-sram-bounds.py', ['--cases', str(cases), '--memory-size', '0x58000']),
        ('transfer', 'acpm-transfer-bounds.py', ['--cases', str(here / 'acpm-channel-transfer.c')]),
    ]:
        cmd = [sys.executable, str(here / runner), sys.argv[1], *extra]
        if output:
            cmd += ['--output-dir', str(output / name)]
        subprocess.run(cmd, check=True)
