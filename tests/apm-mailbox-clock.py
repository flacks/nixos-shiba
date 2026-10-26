#!/usr/bin/env python3
"""Execute the actual APM PCLK C with modeled CCF/genpd/MMIO/devres."""
from pathlib import Path
import re,subprocess,sys,tempfile
from contextlib import nullcontext
root=Path(sys.argv[1]); driver=root/'drivers/clk/samsung/clk-shiba-apm.c'
if driver.exists():
    source=driver.read_text().split('static const struct of_device_id')[0]
    source=re.sub(r'^#include [^\n]+\n','',source,flags=re.M)
elif '--feature-stub' in sys.argv:
    source='static int shiba_apm_probe(struct platform_device *p) { return -ENODEV; }\nstatic int shiba_apm_runtime_suspend(struct device *d) { return -EBUSY; }\n'
else:
    raise SystemExit('Missing APM mailbox PCLK provider')
body=Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL */',source)
out=Path(sys.argv[sys.argv.index('--output-dir')+1]) if '--output-dir' in sys.argv else None
if out:out.mkdir(exist_ok=False,parents=True)
with nullcontext(str(out)) if out else tempfile.TemporaryDirectory(prefix='shiba-apm-clock-') as folder:
    c=Path(folder)/'actual.c';binary=Path(folder)/'actual';c.write_text(body)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-function','-Wno-unused-variable','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
