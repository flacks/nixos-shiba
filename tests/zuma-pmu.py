#!/usr/bin/env python3
"""Compile actual PMU probe/tables/SMC code and regmap UPDATE dispatch.

Devres, MMIO, CPU setup and EL3 are host models, not hardware validation.
"""
from pathlib import Path
import argparse, re, subprocess, tempfile
p=argparse.ArgumentParser();p.add_argument('kernel',type=Path);p.add_argument('--output-dir',type=Path);p.add_argument('--mode',choices=['probe','access','full'],default='full');args=p.parse_args()
root=args.kernel
soc=(root/'drivers/soc/samsung/gs101-pmu.c').read_text()
probe=(root/'drivers/soc/samsung/exynos-pmu.c').read_text()
core=(root/'drivers/base/regmap/regmap.c').read_text()
def function(source,name):
    m=re.search(r'^(?:static )?(?:int|bool|u32) '+name+r'\([^;{]*\)\n\{',source,re.M)
    if not m: raise ValueError('missing function '+name)
    start=m.start();end=source.index('{',start)+1;depth=1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    return source[start:end]
def initializer(source,kind,name):
    m=re.search(r'^(?:static )?const struct '+kind+' '+name+r'(?:\[\])? = \{.*?^\};',source,re.M|re.S)
    if not m: raise ValueError('missing initializer '+name)
    return m.group(0)
header=(root/'drivers/soc/samsung/exynos-pmu.h').read_text()
header=re.sub(r'^#include[^\n]*\n','',header,flags=re.M)
registers=(root/'include/linux/soc/samsung/exynos-regs-pmu.h').read_text()
registers=re.sub(r'^#include[^\n]*\n','',registers,flags=re.M)
ctx=probe[probe.index('struct exynos_pmu_context {'):probe.index('/* forward declaration */')]
soc=re.sub(r'^#include[^\n]*\n','',soc,flags=re.M)
ranges='\n'.join(function(core,n) for n in ['regmap_reg_in_ranges','regmap_check_range_table','regmap_writeable','regmap_readable','regmap_volatile','_regmap_update_bits'])
body=Path(__file__).with_suffix('.c').read_text()
for tag,value in {'HEADER':header+'\n'+registers,'CONTEXT':ctx+'\n'+function(probe,'pmu_raw_readl'),'RANGES':ranges,'SOC':soc,'CONFIG':initializer(probe,'regmap_config','regmap_smccfg')+'\n'+initializer(probe,'of_device_id','exynos_pmu_of_device_ids')+'\n'+initializer(probe,'mfd_cell','exynos_pmu_devs'),'PROBE':function(probe,'exynos_pmu_probe')}.items():
    body=body.replace('/* ACTUAL '+tag+' */',value)
def run(out):
    out.mkdir(parents=True,exist_ok=True);c=out/'test.c';b=out/'test';c.write_text(body)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-sign-compare','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(b)],check=True)
    subprocess.run([str(b),args.mode],check=True)
if args.output_dir: run(args.output_dir)
else:
    with tempfile.TemporaryDirectory() as tmp: run(Path(tmp))
