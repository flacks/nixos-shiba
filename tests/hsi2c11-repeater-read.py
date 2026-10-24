"""Actual one-shot repeater C and IRQ engine against the retained fault fixture.

Regmap/client lifetime is modeled here. hsi2c11-i2c-core.py separately executes
the actual regmap-I2C transport and I2C core for the same address/read shape.
"""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(sys.argv[1]).resolve()
header = root / 'drivers/i2c/busses/i2c-exynos5-shiba-repeater.h'
assert header.exists(), 'RED: the fixed read-only repeater diagnostic is missing'
fixture = ast.parse(Path(__file__).with_name('hsi2c11-id-read.py').read_text())
parts = {n.targets[0].id: ast.literal_eval(n.value) for n in fixture.body
         if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
         and n.targets[0].id in ('prefix', 'suffix', 'regmap_stubs')}

def change(text, old, new):
    assert text.count(old) == 1, 'fixture changed at ' + old
    return text.replace(old, new)

prefix = change(parts['prefix'],
    'enum { expected_len=REVISION_MODE?2:1, expected_reg=REVISION_MODE?4:2 };',
    'enum { expected_len=1, expected_reg=0xb0 };')
prefix = change(prefix, 'static u8 pid;', 'static u8 pid;\nstatic unsigned int forced_revision=256;')
prefix = change(prefix, 'mmio[0x70/4]==0x07a09400', 'mmio[0x70/4]==0x07a0f800')
prefix = change(prefix, 'REGMAP_INIT_FAIL, REGMAP_READ_FAIL };',
                'REGMAP_INIT_FAIL, REGMAP_READ_FAIL, REGMAP_NO_TRANSFER };')
regmap = change(parts['regmap_stubs'], 'addr==0x25', 'addr==0x3e')
regmap = change(regmap, 'config->max_register==5', 'config->max_register==0xb0')
regmap = change(regmap, '(reg==4||reg==5)', '(reg==0xb0)')
suffix = parts['suffix']
suffix = change(suffix, 'reg==4&&length==2', 'reg==0xb0&&length==1')
suffix = change(suffix, 'if(scenario==REGMAP_READ_FAIL)return -EIO;',
                'if(scenario==REGMAP_READ_FAIL)return -EIO;\n if(scenario==REGMAP_NO_TRANSFER)return 0;')
assert suffix.count('{0x25,') == 2
suffix = suffix.replace('{0x25,', '{0x3e,')
for old, new in [('shiba_hsi2c_id_attempted', 'shiba_hsi2c_repeater_attempted'),
                 ('shiba_hsi2c_read_identity', 'shiba_hsi2c_read_repeater'),
                 ('struct shiba_hsi2c_id', 'struct shiba_hsi2c_repeater')]:
    assert old in suffix
    suffix = suffix.replace(old, new)
suffix = change(suffix,
    'pid=sc==PID79?0x79:sc==BAD_PID?0xff:0x59;',
    'pid=sc==PID79?3:sc==BAD_PID?0xff:2;\n if(forced_revision<256)pid=forced_revision;\n ')
suffix = change(suffix,
    'if(sc==NORMAL||sc==PID79||sc==RX_BYTE_FIRST||sc==RX_DONE_FIRST||',
    'if((sc==NORMAL&&(payload>=1&&payload<=3))||sc==PID79||sc==RX_BYTE_FIRST||sc==RX_DONE_FIRST||')
suffix = change(suffix, 'assert(run(NORMAL,0,0)==0);', '''
 for(unsigned int value=0;value<256;value++){
  forced_revision=value;
  assert(run(NORMAL,0,0)==(value>=1&&value<=3?0:-ENODEV));
  assert(id.value==value&&starts==2&&tx_writes==1&&rx_reads==1);
 }
 forced_revision=256;
 assert(run(REGMAP_NO_TRANSFER,0,0)==-EIO&&starts==0);
 assert(run(NORMAL,0,0)==0);''')
suffix = change(suffix,
    'printf("%u actual-C %s one-shot/IRQ/FIFO/deadline/failure cases passed\\n",cases,REGMAP_MODE?"regmap revision (regmap lifecycle mocked)":REVISION_MODE?"revision":"PID");',
    'printf("%u actual-C repeater revision/lifecycle/IRQ/FIFO/deadline cases passed\\n",cases);')
raw = (root / 'drivers/i2c/busses/i2c-exynos5.c').read_text()
registers = raw[raw.index('/* Register Map */'):raw.index('enum i2c_type_exynos')]
with tempfile.TemporaryDirectory(prefix='shiba-repeater-read-') as d:
    q = Path(d)
    (q / 'linux').mkdir()
    for name in ['atomic.h', 'cpumask.h', 'irq.h', 'jiffies.h', 'regmap.h']:
        (q / 'linux' / name).write_text('')
    source = ('#define REVISION_MODE 0\n#define REGMAP_MODE 1\n'
              '#define CONFIG_SHIBA_HSI2C11_REPEATER_READ 1\n' + prefix + registers + regmap +
              '\n#define jiffies observed_jiffies()\n#include "' + str(header) +
              '"\n#undef jiffies\n' + suffix)
    (q / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-function', '-Wno-unused-parameter', '-I', str(q),
                    str(q / 'test.c'), '-o', str(q / 'test')], check=True)
    subprocess.run([str(q / 'test')], check=True, timeout=5)
