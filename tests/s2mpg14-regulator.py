#!/usr/bin/env python3
"""Actual regulator descriptors/helpers and probe; modeled OF/devres boundary."""
from pathlib import Path
import re, subprocess, sys, tempfile
root=Path(sys.argv[1]);path=root/'drivers/regulator/s2mpg14-regulator.c'
if not path.exists():
 print('No S2MPG14 regulator provider: declared USB rails cannot register',file=sys.stderr);sys.exit(1)
source=path.read_text()
source=source[source.index('static const struct regulator_ops'):source.index('static const struct platform_device_id')]
header=(root/'include/linux/mfd/samsung/s2mpg14.h').read_text()
header='\n'.join(x for x in header.splitlines() if x.startswith('#define S2MPG14_'))
helpers=(root/'drivers/regulator/helpers.c').read_text()
def function(name):
 start=re.search(r'^(?:static )?int '+name+r'\(',helpers,re.M).start()
 brace=helpers.index('{',start);depth=1;end=brace+1
 while depth:
  depth+=(helpers[end]=='{')-(helpers[end]=='}');end+=1
 return helpers[start:end]
names=['regulator_is_enabled_regmap','regulator_enable_regmap','regulator_disable_regmap','regulator_get_voltage_sel_regmap','regulator_set_voltage_sel_regmap','regulator_desc_list_voltage_linear','regulator_list_voltage_linear','regulator_map_voltage_linear']
body=Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL CONSTANTS */',header).replace('/* ACTUAL HELPERS */','\n'.join(map(function,names))).replace('/* ACTUAL DRIVER */',source)
with tempfile.TemporaryDirectory() as tmp:
 c=Path(tmp)/'test.c';b=Path(tmp)/'test';c.write_text(body)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(b)],check=True)
 subprocess.run([str(b)],check=True,timeout=15)
