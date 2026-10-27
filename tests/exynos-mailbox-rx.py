#!/usr/bin/env python3
"""Replay the opt-in Exynos RX endpoint with modeled IRQ/MMIO boundaries."""
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
cmd = [sys.executable, str(here / 'exynos-mailbox-policy.py'), sys.argv[1],
       '--cases', str(here / 'exynos-mailbox-rx.c')]
if '--output-dir' in sys.argv:
    cmd += ['--output-dir', sys.argv[sys.argv.index('--output-dir') + 1]]
subprocess.run(cmd, check=True)
