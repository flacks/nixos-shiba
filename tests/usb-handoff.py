"""Execute the early USB topology adapter against modeled OF boundaries."""
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
path = root / 'drivers/soc/samsung/shiba-usb-handoff.c'
if path.exists():
    source = '\n'.join(l for l in path.read_text().splitlines() if not l.startswith('#include'))
else:
    source = 'static int shiba_usb_handoff_init(void){return 0;}\nstatic int shiba_usb_handoff_cleanup(void){return 0;}'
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
