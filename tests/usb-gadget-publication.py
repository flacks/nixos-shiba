#!/usr/bin/env python3
"""Actual UDC registration/stop, with modeled device publication and allocation."""
from pathlib import Path
from contextlib import nullcontext
import re
import subprocess
import sys
import tempfile
root = Path(sys.argv[1])
source = (root / 'drivers/usb/gadget/udc/core.c').read_text()
def function(name):
    match = re.search(r'^(?:static inline )?[^;\n]*\b' + name + r'\([^;]*?\)\s*\n\{', source, re.M)
    assert match, name
    end = source.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]
body = Path(__file__).with_suffix('.c').read_text().replace(
    '/* ACTUAL */', '\n\n'.join(function(n) for n in ['usb_add_gadget', 'usb_gadget_udc_stop_locked']))
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='usb-gadget-publication-') as temp:
    c = Path(temp) / 'actual.c'
    exe = Path(temp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
