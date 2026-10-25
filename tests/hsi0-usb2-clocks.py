#!/usr/bin/env python3
"""Actual retained HSI0 provider with modeled PM/CCF/devres/MMIO."""
from contextlib import nullcontext
from pathlib import Path
import re
import subprocess
import sys
import tempfile
root = Path(sys.argv[1])
driver = root / 'drivers/clk/samsung/clk-shiba-hsi0.c'
if not driver.exists():
    raise SystemExit('MISSING FEATURE: retained HSI0 USB2 CCF provider')
source = (root / 'include/dt-bindings/clock/google,shiba-hsi0-usb2.h').read_text()
source += '\n' + (root / 'drivers/clk/samsung/clk-shiba-hsi0-state.h').read_text()
source += '\n' + driver.read_text().split('static const struct of_device_id')[0]
source = re.sub(r'^#include [^\n]+\n', '', source, flags=re.M)
body = Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL */', source)
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='hsi0-provider-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
