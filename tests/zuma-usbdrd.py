#!/usr/bin/env python3
"""Actual Exynos2200/Zuma DRD callbacks and generic-PHY init/exit refcounts.

Clocks, regulators, PMU, MMIO, runtime PM and locks are host models.
"""
from pathlib import Path
import argparse,re,subprocess,tempfile
p=argparse.ArgumentParser();p.add_argument('kernel',type=Path);p.add_argument('--output-dir',type=Path);p.add_argument('--mode',choices=['child','child-exit','reset','isolation','exit-retry','exit-applied','reuse','xlate','probe','full'],default='full');args=p.parse_args()
s=(args.kernel/'drivers/phy/samsung/phy-exynos5-usbdrd.c').read_text();core=(args.kernel/'drivers/phy/phy-core.c').read_text()
def function(source,name):
    m=re.search(r'^(?:static )?(?:int|void|bool|struct phy \*)\s*'+name+r'\([^;{]*\)\n\{',source,re.M)
    if not m:raise ValueError('missing function '+name)
    start=m.start();end=source.index('{',start)+1;depth=1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    return source[start:end]
def initializer(source,name):
    m=re.search(r'^static const [^;{]+\b'+name+r'(?:\[\])? = \{.*?^\};',source,re.M|re.S)
    if not m:raise ValueError('missing initializer '+name)
    return m.group(0)
constants=s[s.index('/* Exynos USB PHY registers */'):s.index('#define KHZ')]
registers=(args.kernel/'include/linux/soc/samsung/exynos-regs-pmu.h').read_text()
constants+='\n'+re.sub(r'^#include[^\n]*\n','',registers,flags=re.M)
types=s[s.index('enum exynos5_usbdrd_phy_id {'):s.index('/**\n * struct exynos5_usbdrd_phy')]
context=s[s.index('struct exynos5_usbdrd_phy {'):s.index('/*\n * exynos5_rate_to_clk')]
functions=[]
for name in ['exynos5_usbdrd_phy_isol','exynos2200_usbdrd_phy_isol','exynos2200_usbdrd_utmi_init','exynos2200_usbdrd_link_init','exynos2200_usbdrd_link_attach_detach_pipe3_phy','exynos2200_usbdrd_phy_init','exynos2200_usbdrd_phy_exit','exynos2200_usbdrd_phy_power_on']:
    if re.search(r'^(?:static )?(?:int|void)\s+'+name+r'\(',s,re.M):functions.append(function(s,name))
config='\n'.join(initializer(s,n) for n in ['exynos2200_usbdrd_phy_ops','phy_cfg_exynos2200','exynos5_clk_names','exynos2200_usb32drd_phy'])
if 'static const struct exynos5_usbdrd_phy_drvdata zuma_usb32drd_phy' in s:config+='\n'+initializer(s,'zuma_usb32drd_phy')
match=initializer(s,'exynos5_usbdrd_phy_of_match');others=set(re.findall(r'\.data\s*=\s*&([a-zA-Z0-9_]+)',match))-{'exynos2200_usb32drd_phy','zuma_usb32drd_phy'}
config+='\n'+'\n'.join('#define '+n+' (*(const struct exynos5_usbdrd_phy_drvdata *)NULL)' for n in sorted(others))+'\n'+match
probe=function(s,'exynos5_usbdrd_phy_probe')
resource=probe[probe.index('\tif (of_property_present(dev->of_node, "reg-names"))'):probe.index('\n\t/*\n\t * USB32DRD')]
loop_start=probe.index('\tfor (i = 0; i < ');loop_end=probe.index('\n\tphy_provider =',loop_start)
creation=probe[loop_start:loop_end]
boundaries='static int probe_resources(struct platform_device *pdev, struct exynos5_usbdrd_phy *phy_drd, const struct exynos5_usbdrd_phy_drvdata *drv_data) { struct device *dev=&pdev->dev;\n'+resource+'\nreturn 0; }\n'
boundaries+='static int probe_create_phys(struct device *dev, struct exynos5_usbdrd_phy *phy_drd, const struct exynos5_usbdrd_phy_drvdata *drv_data) { int i,channel=0; u32 pmu_offset; struct regmap *reg_pmu=&pmu;\n'+creation+'\nreturn 0; }\n'
body=Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL PROBE BOUNDARIES */',boundaries)
for tag,value in {'CONSTANTS':constants,'TYPES':types+'\n'+context,'CORE':'\n'.join(function(core,n) for n in ['phy_init','phy_exit','phy_power_on','phy_power_off']),'CALLBACKS':'\n'.join(functions)+'\n'+function(s,'exynos5_usbdrd_phy_xlate'),'CONFIG':config}.items():body=body.replace('/* ACTUAL '+tag+' */',value)
def run(out):
    out.mkdir(parents=True,exist_ok=True);c=out/'actual.c';b=out/'actual';c.write_text(body)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-sign-compare','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(b)],check=True)
    subprocess.run([str(b),args.mode],check=True)
if args.output_dir:run(args.output_dir)
else:
    with tempfile.TemporaryDirectory() as tmp:run(Path(tmp))
