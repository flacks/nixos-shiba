#!/usr/bin/env python3
"""Actual read-only boot clock with modeled CCF/OF/MMIO/devres."""
from pathlib import Path
from contextlib import nullcontext
import re,subprocess,sys,tempfile
root=Path(sys.argv[1]);driver=root/'drivers/clk/samsung/clk-shiba-apm-boot.c'
if driver.exists():
    source=re.sub(r'^#include [^\n]+\n','',driver.read_text().split('static const struct of_device_id')[0],flags=re.M)
elif '--feature-stub' in sys.argv:
    source='static int shiba_apm_boot_probe(struct platform_device *p) { return -ENODEV; }\n'
else:
    raise SystemExit('Missing read-only boot clock')
body=Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL */',source)
out=Path(sys.argv[sys.argv.index('--output-dir')+1]) if '--output-dir' in sys.argv else None
if out:out.mkdir(exist_ok=False,parents=True)
with nullcontext(str(out)) if out else tempfile.TemporaryDirectory(prefix='apm-boot-clock-') as folder:
    c=Path(folder)/'actual.c';binary=Path(folder)/'actual';c.write_text(body)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-function','-fsanitize=undefined','-fno-sanitize-recover=all',*(['-DCONFIG_SHIBA_APM_BOOT_CLOCK_WINDOW_MS='+sys.argv[sys.argv.index('--window-ms')+1]] if '--window-ms' in sys.argv else []),str(c),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
