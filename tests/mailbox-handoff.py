#!/usr/bin/env python3
"""Execute the actual bounded mailbox handoff observer with modeled OF/MMIO/time."""
from pathlib import Path
from contextlib import nullcontext
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / 'drivers/soc/samsung/shiba-mailbox-handoff.c').read_text()
source = re.sub(r'^#include[^\n]*\n|^#define pr_fmt[^\n]*\n', '', source, flags=re.M)
body = Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL SOURCE */', source)
out = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if out:
    out.mkdir(parents=True, exist_ok=False)
with nullcontext(str(out)) if out else tempfile.TemporaryDirectory(prefix='mailbox-handoff-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, timeout=10)
