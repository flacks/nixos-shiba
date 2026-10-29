"""Run the UFS adapter, actual OF attach and fixed-clock setup with host models."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
path = root / 'drivers/soc/samsung/shiba-ufs-handoff.c'
if path.exists():
    source = '\n'.join(l for l in path.read_text().splitlines() if not l.startswith('#include'))
else:
    source = 'static int shiba_ufs_handoff_init(void){return 0;}\nstatic int shiba_ufs_handoff_cleanup(void){return 0;}'
fixture = Path(__file__).with_suffix('.c').read_text()
assert fixture.count('/* ACTUAL_SOURCE */') == 1
dynamic = (root / 'drivers/of/dynamic.c').read_text()
fixed = (root / 'drivers/clk/clk-fixed-rate.c').read_text()
attach = re.search(r'static void __of_attach_node\(.*?\n\}', dynamic, re.S)
setup = re.search(r'static struct clk_hw \*_of_fixed_clk_setup\(.*?\n\}', fixed, re.S)
assert attach and setup
assert fixture.count('/* ACTUAL_ATTACH_NODE */') == 1
assert fixture.count('/* ACTUAL_FIXED_CLOCK_SETUP */') == 1
fixture = fixture.replace('/* ACTUAL_ATTACH_NODE */', attach.group())
fixture = fixture.replace('/* ACTUAL_FIXED_CLOCK_SETUP */', setup.group())
with tempfile.TemporaryDirectory(prefix='shiba-ufs-topology-') as tmp:
    c = Path(tmp) / 'actual.c'
    c.write_text(fixture.replace('/* ACTUAL_SOURCE */', source))
    exe = Path(tmp) / 'actual'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-sign-compare',
                    '-Wno-misleading-indentation', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
