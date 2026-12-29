#!/usr/bin/env python3
"""Actual ACPM bus/init and regmap UPDATE dispatch against profile access tables."""
from pathlib import Path
import re, subprocess, sys, tempfile
root=Path(sys.argv[1]);s=(root/'drivers/mfd/sec-acpm.c').read_text();core=(root/'drivers/base/regmap/regmap.c').read_text()
def function(source,name):
 m=re.search(r'^(?:static )?(?:int|bool) '+name+r'\([^;{]*\)\n\{',source,re.M);start=m.start();brace=source.index('{',start);end=brace+1;depth=1
 while depth:
  depth+=(source[end]=='{')-(source[end]=='}');end+=1
 return source[start:end]
interface=(root/'include/linux/firmware/samsung/exynos-acpm-protocol.h').read_text();interface=re.sub(r'^#include[^\n]*\n','',interface,flags=re.M)
constants='\n'.join(x for x in (root/'include/linux/mfd/samsung/s2mpg14.h').read_text().splitlines() if x.startswith('#define S2MPG14_'))
config=s[s.index('static const struct regmap_range s2mpg14_common_registers'):s.index('struct sec_pmic_acpm_shared_bus_context {')]
bus=s[s.index('struct sec_pmic_acpm_shared_bus_context {'):s.index('static int sec_pmic_acpm_probe')]
base=Path(__file__).with_name('pmic-regmap.c').read_text();boundary=base.index('enum opcode {');end=base.index('int main(void)')
record=base[boundary:end]
body=Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL INTERFACE */',interface).replace('/* ACTUAL CONFIG */',constants+'\n'+config)
body=body.replace('/* ACTUAL RANGE */','\n'.join(function(core,n) for n in ['regmap_reg_in_ranges','regmap_check_range_table','regmap_writeable','regmap_readable','regmap_volatile','_regmap_update_bits']))
body=body.replace('/* ACTUAL BUS */',bus).replace('/* FIRMWARE MODEL */',record)
profiles = [[], ['-DCONFIG_SHIBA_RAM_TOUCH_PROVIDER=1']]
if 'CONFIG_SHIBA_RAM_TOUCH_POWER' in bus:
 profiles.append([*profiles[1], '-DCONFIG_SHIBA_RAM_TOUCH_POWER=1'])
elif '--require-power' in sys.argv[2:]:
 raise SystemExit('Missing RAM touch power guard on the ACPM bus')
with tempfile.TemporaryDirectory() as tmp:
 c=Path(tmp)/'test.c';b=Path(tmp)/'test';c.write_text(body)
 flags=['-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-sign-compare','-fsanitize=undefined','-fno-sanitize-recover=all']
 for profile in profiles:
  subprocess.run(['cc', *flags, *profile, str(c), '-o', str(b)], check=True)
  subprocess.run([str(b)], check=True)
