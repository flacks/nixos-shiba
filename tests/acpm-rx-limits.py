#!/usr/bin/env python3
"""Exercise actual ACPM discovery against explicit per-profile work limits."""
from pathlib import Path
import subprocess
import sys
here = Path(__file__).resolve().parent
cmd = [sys.executable, str(here / 'acpm-sram-bounds.py'), sys.argv[1],
       '--cases', str(here / 'acpm-rx-limits.c')]
if '--output-dir' in sys.argv:
    cmd += ['--output-dir', sys.argv[sys.argv.index('--output-dir') + 1]]
subprocess.run(cmd, check=True)
