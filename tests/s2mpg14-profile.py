#!/usr/bin/env python3
"""Compile real sec-acpm match data; a new PMIC must select its own profile."""
from pathlib import Path
import re, subprocess, sys, tempfile
s=(Path(sys.argv[1])/'drivers/mfd/sec-acpm.c').read_text()
struct=s[s.index('struct sec_pmic_acpm_platform_data {'):s.index('static const struct regmap_range')]
profiles=s[s.index('static const struct sec_pmic_acpm_platform_data s2mpg10_data'):s.index('MODULE_DEVICE_TABLE(of, sec_pmic_acpm_of_match);')]
configs=sorted(set(re.findall(r'&([a-z0-9_]+_regmap_config_[a-z]+)',profiles)))
code='#include <assert.h>\n#include <stdbool.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <string.h>\ntypedef uint8_t u8;\nenum {S2MPG10,S2MPG11,S2MPG14};\nstruct regmap_config {int unused;};\nstruct of_device_id {const char *compatible;const void *data;};\n'
code+='\n'.join('static const struct regmap_config '+n+';' for n in configs)+'\n'+struct+profiles
code+='\nint main(void) {\n const struct sec_pmic_acpm_platform_data *p=NULL;\n for(unsigned i=0;sec_pmic_acpm_of_match[i].compatible;i++)\n  if(!strcmp(sec_pmic_acpm_of_match[i].compatible,"samsung,s2mpg14-pmic"))p=sec_pmic_acpm_of_match[i].data;\n if(!p){fputs("S2MPG14 has no dedicated ACPM profile\\n",stderr);return 1;}\n assert(p->device_type==S2MPG14 && p->acpm_chan_id==2 && p->speedy_channel==0);\n assert(p->regmap_cfg_common && p->regmap_cfg_pmic && !p->regmap_cfg_rtc && !p->regmap_cfg_meter);\n assert(s2mpg10_data.device_type==S2MPG10 && s2mpg10_data.regmap_cfg_rtc && s2mpg10_data.regmap_cfg_meter);\n assert(s2mpg11_data.device_type==S2MPG11 && s2mpg11_data.speedy_channel==1 && s2mpg11_data.regmap_cfg_meter);\n puts("S2MPG14: distinct regulators-only ACPM profile; legacy profiles retained");\n}\n'
with tempfile.TemporaryDirectory() as tmp:
 c=Path(tmp)/'test.c';b=Path(tmp)/'test';c.write_text(code)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-fsanitize=undefined',str(c),'-o',str(b)],check=True)
 subprocess.run([str(b)],check=True)
