"""Exercise the peripheral-only USB handoff with TCPM and reboot mode disabled."""
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
path = root / 'drivers/soc/samsung/shiba-usb-handoff.c'
source = '\n'.join(line for line in path.read_text().splitlines() if not line.startswith('#include'))
fixture = Path(__file__).with_suffix('.c').read_text()
assert fixture.count('/* ACTUAL_SOURCE */') == 1
with tempfile.TemporaryDirectory(prefix='shiba-usb-topology-') as tmp:
    c = Path(tmp) / 'actual.c'
    c.write_text(fixture.replace('/* ACTUAL_SOURCE */', source))
    exe = Path(tmp) / 'actual'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-sign-compare',
                    '-Wno-misleading-indentation', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
