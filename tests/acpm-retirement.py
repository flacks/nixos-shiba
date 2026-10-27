#!/usr/bin/env python3
"""Run actual ACPM receive retirement against modeled SRAM and caller buffers."""
from pathlib import Path
import subprocess
import sys
here = Path(__file__).resolve().parent
cmd = [sys.executable, str(here / 'acpm-transfer-bounds.py'), sys.argv[1],
       '--cases', str(here / 'acpm-retirement.c'), '--real-prepare', '--real-response']
if '--output-dir' in sys.argv:
    cmd += ['--output-dir', sys.argv[sys.argv.index('--output-dir') + 1]]
subprocess.run(cmd, check=True)
