#!/usr/bin/env python3
"""Run the actual fixed LDO19 same-value write batch with modeled firmware/MMIO/time."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / 'drivers/soc/samsung/shiba-pmic-id.c').read_text()
source = re.sub(r'^#include[^\n]*\n|^#define pr_fmt[^\n]*\n', '', source, flags=re.M)
body = Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL SOURCE */', source)
with tempfile.TemporaryDirectory(prefix='shiba-pmic-rewrite-') as tmp:
    c, binary = Path(tmp) / 'actual.c', Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, timeout=10)
