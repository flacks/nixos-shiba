#!/usr/bin/env python3
"""Replay restricted ACPM queue discovery against overlapping SRAM layouts."""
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
table += f'#define CAPTURED_TABLE_OFFSET {fixture["table_offset"]}U\n'
with tempfile.TemporaryDirectory(prefix='acpm-layout-') as tmp:
    cases = Path(tmp) / 'cases.c'
    cases.write_text((here / 'acpm-disjoint-layout.c').read_text().replace(
        '/* CAPTURED TABLE */', table))
    cmd = [sys.executable, str(here / 'acpm-sram-bounds.py'), sys.argv[1],
           '--cases', str(cases), '--memory-size', '0x58000']
    if '--output-dir' in sys.argv:
        cmd += ['--output-dir', sys.argv[sys.argv.index('--output-dir') + 1]]
    subprocess.run(cmd, check=True)
