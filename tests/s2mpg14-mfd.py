#!/usr/bin/env python3
"""Actual ACPM probe/config and sec-common child/PM paths; kernel boundaries modeled."""
from pathlib import Path
import re, subprocess, sys, tempfile
root=Path(sys.argv[1]);s=(root/'drivers/mfd/sec-acpm.c').read_text();core=(root/'drivers/mfd/sec-common.c').read_text()
def function(source,name):
 m=re.search(r'^(?:static )?(?:int|void) '+name+r'\(',source,re.M);start=m.start();brace=source.index('{',start);end=brace+1;depth=1
 while depth:
  depth+=(source[end]=='{')-(source[end]=='}');end+=1
 return source[start:end]
header=(root/'include/linux/mfd/samsung/s2mpg14.h').read_text()
constants='\n'.join(x for x in header.splitlines() if x.startswith('#define S2MPG14_'))
profile=s[s.index('struct sec_pmic_acpm_platform_data {'):s.index('static const struct regmap_range')]
config=s[s.index('static const struct regmap_range s2mpg14_common_registers'):s.index('struct sec_pmic_acpm_shared_bus_context {')]
profile_data=s[s.index('static const struct sec_pmic_acpm_platform_data s2mpg10_data'):s.index('MODULE_DEVICE_TABLE(of, sec_pmic_acpm_of_match);')]
dummies=sorted(set(re.findall(r'&([a-z0-9_]+_regmap_config_[a-z]+)',profile_data))-{'s2mpg14_regmap_config_common','s2mpg14_regmap_config_pmic'})
configs='\n'.join('static const struct regmap_config '+n+'={.name="legacy"};' for n in dummies)
enum=re.search(r'enum sec_device_type \{.*?\};',(root/'include/linux/mfd/samsung/core.h').read_text(),re.S)[0]
cells='\n'.join(re.findall(r'static const struct mfd_cell \w+\[\] = \{.*?\n\};',core,re.S))
body=Path(__file__).with_suffix('.c').read_text()
body=body.replace('/* ACTUAL TYPES */',enum+'\n'+constants+'\n'+profile)
body=body.replace('/* ACTUAL CONFIG */',config+'\n'+configs+'\n'+profile_data)
body=body.replace('/* ACTUAL PROBES */',function(s,'sec_pmic_acpm_probe'))
body=body.replace('/* ACTUAL CORE */',cells+'\n'+function(core,'sec_pmic_probe')+'\n'+function(core,'sec_pmic_suspend')+'\n'+function(core,'sec_pmic_resume'))
with tempfile.TemporaryDirectory() as tmp:
 c=Path(tmp)/'test.c';b=Path(tmp)/'test';c.write_text(body)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(b)],check=True)
 subprocess.run([str(b)],check=True)
