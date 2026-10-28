#!/usr/bin/env python3
"""Compile the actual sec-acpm bus against its real ACPM interface, without I/O."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / 'drivers/mfd/sec-acpm.c').read_text()
interface = (root / 'include/linux/firmware/samsung/exynos-acpm-protocol.h').read_text()
interface = re.sub(r'^#include[^\n]*\n', '', interface, flags=re.M)
start = source.index('struct sec_pmic_acpm_shared_bus_context {')
end = source.index('static struct regmap *sec_pmic_acpm_regmap_init', start)
constants = '\n'.join(re.search(r'^#define '+n+r'[^\n]*', source, re.M)[0]
                      for n in ('ACPM_ADDR_BITS', 'ACPM_MAX_BULK_DATA'))
core = (root / 'drivers/base/regmap/regmap.c').read_text()
ranges = core[core.index('bool regmap_reg_in_ranges('):core.index('EXPORT_SYMBOL_GPL(regmap_reg_in_ranges);')]
body = Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL RANGE */', ranges)
body = body.replace('/* ACTUAL INTERFACE */', interface)
body = body.replace('/* ACTUAL BUS */', constants+'\n'+source[start:end])
with tempfile.TemporaryDirectory(prefix='shiba-pmic-regmap-') as tmp:
    c, binary = Path(tmp) / 'actual.c', Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-sign-compare',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, timeout=10)
