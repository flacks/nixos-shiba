#!/usr/bin/env python3
"""Execute actual UDC/DWC3 connection boundaries with modeled hardware."""
from pathlib import Path
from contextlib import nullcontext
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])


def function(file, name):
    source = (root / file).read_text()
    m = re.search(r'^(?:static )?[^;\n]*\b' + name + r'\([^;]*?\)\s*(?:__must_hold\([^\n]+\)\s*)?\n\{', source, re.M)
    assert m, name
    end = source.index('{', m.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[m.start():end]


udc = 'drivers/usb/gadget/udc/core.c'
names = ['usb_gadget_connect_locked', 'usb_gadget_disconnect_locked',
         'usb_udc_connect_control_locked', 'usb_gadget_deactivate', 'usb_gadget_activate']
red = '--red' in sys.argv
if not red:
    names += ['usb_udc_vbus_handler_sync']
body = Path(__file__).with_suffix('.c').read_text()
body = body.replace('/* ACTUAL_UDC */', '\n\n'.join(function(udc, n) for n in names))
body = body.replace('/* ACTUAL_DWC3 */', '\n\n'.join(function('drivers/usb/dwc3/gadget.c', n) for n in ['dwc3_gadget_soft_disconnect', 'dwc3_gadget_soft_connect']))
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='usb2-connection-') as tmp:
    c = Path(tmp) / 'actual.c'
    exe = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    *(['-DRED'] if red else []), str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
