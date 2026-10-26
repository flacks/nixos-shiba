#!/usr/bin/env python3
"""Execute actual ACPM probe/discovery with modeled OF/MMIO/devres/mailbox."""
from contextlib import nullcontext
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / 'drivers/firmware/samsung/exynos-acpm.c').read_text()


def function(name):
    match = re.search(r'^(?:static )?(?:int|void|bool)\s+' + name + r'\([^;]*?\)\n\{', source, re.M)
    if not match:
        raise SystemExit(f'missing actual function: {name}')
    end = source.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


body = Path(__file__).with_suffix('.c').read_text()
structs = '\n'.join(re.search(r'^struct ' + name + r' \{.*?^\};', source, re.M | re.S).group()
                    for name in ['acpm_shmem', 'acpm_chan_shmem'])
body = body.replace('/* ACTUAL STRUCTS */', structs)
body = body.replace('/* ACTUAL MATCH DATA */', re.search(r'^struct acpm_match_data \{.*?^\};', source, re.M | re.S).group())
names = ['acpm_chan_shmem_get_params', 'acpm_achan_alloc_cmds',
         'acpm_free_mbox_chans', 'acpm_channels_init', 'acpm_clk_pdev_unregister', 'acpm_probe']
helper = function('acpm_sram_range') if 'static bool acpm_sram_range(' in source else ''
body = body.replace('/* ACTUAL FUNCTIONS */', helper + '\n' + '\n'.join(function(n) for n in names))
body = body.replace('/* RANGE ORACLE */', '#define HAS_RANGE_HELPER 1' if helper else '')
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='acpm-sram-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
