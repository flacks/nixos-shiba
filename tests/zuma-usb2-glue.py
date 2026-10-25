#!/usr/bin/env python3
"""Run the actual Zuma USB2 glue with modeled kernel/hardware boundaries."""
from pathlib import Path
from contextlib import nullcontext
import json
import re
import subprocess
import sys
import tempfile

driver = Path(sys.argv[1]) / 'drivers/usb/dwc3/dwc3-zuma.c'
if not driver.exists():
    print(json.dumps(dict(passed=False, reason='Zuma USB2 glue is absent')))
    raise SystemExit(1)
source = driver.read_text()
source = re.sub(r'^#include [^\n]+\n', '', source, flags=re.M)
source = source[:source.index('static const struct of_device_id')]
fixture = Path(__file__).with_suffix('.c').read_text()
body = fixture.replace('/* ACTUAL_DRIVER */', source)
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='zuma-usb2-glue-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
