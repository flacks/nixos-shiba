#!/usr/bin/env python3
"""Exercise actual ACPM publication/retirement with faulty index observations."""
from pathlib import Path
import subprocess
import sys
import tempfile
here = Path(__file__).resolve().parent
only = sys.argv[sys.argv.index('--only') + 1] if '--only' in sys.argv else 'all'
assert only in ('tx', 'rx', 'all')
with tempfile.TemporaryDirectory(prefix='acpm-publication-cases-') as tmp:
    cases = Path(tmp) / 'cases.c'
    cases.write_text('#define PUBLICATION_ONLY '+str({'all':0,'tx':1,'rx':2}[only])+'\n'+
                     Path(__file__).with_suffix('.c').read_text())
    cmd = [sys.executable, str(here / 'acpm-transfer-bounds.py'), sys.argv[1],
           '--cases', str(cases), '--real-prepare']
    if '--output-dir' in sys.argv:
        cmd += ['--output-dir', sys.argv[sys.argv.index('--output-dir') + 1]]
    subprocess.run(cmd, check=True)
