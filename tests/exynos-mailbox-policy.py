#!/usr/bin/env python3
"""Execute actual Exynos mailbox probe/send/xlate C with modeled boundaries."""
from contextlib import nullcontext
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / 'drivers/mailbox/exynos-mailbox.c').read_text()


def function(name):
    match = re.search(r'^static [^\n]*\b' + name + r'\([^;]*?\)\n\{', source, re.M)
    if not match:
        raise SystemExit(f'missing actual function: {name}')
    end = source.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


body = Path(__file__).with_suffix('.c').read_text()
body = body.replace('/* ACTUAL MESSAGE */', re.search(
    r'^struct exynos_mbox_msg \{.*?^\};',
    (root / 'include/linux/mailbox/exynos-message.h').read_text(), re.M | re.S).group())
constants = '\n'.join(re.findall(r'^#define EXYNOS[^\n]+', source, re.M))
structs = '\n'.join(re.search(r'^struct ' + n + r' \{.*?^\};', source, re.M | re.S).group()
                    for n in ['exynos_mbox_driver_data', 'exynos_mbox'])
profiles = '\n'.join(re.search(r'^static const struct exynos_mbox_driver_data ' + n +
                              r' = \{.*?^\};', source, re.M | re.S).group()
                     for n in ['exynos850_mbox_data', 'exynos_gs101_mbox_data'])
body = body.replace('/* ACTUAL DATA */', constants + '\n' + structs + '\n' + profiles)
body = body.replace('/* POLICY PRESENT */', '#define HAS_POLLING_POLICY 1'
                    if 'bool preserve_irq_mask;' in source else '')
helpers = ''.join(function(n) + '\n' for n in ['exynos_mbox_validate_data', 'exynos_mbox_polling_ready']
                  if re.search(r'^static [^\n]*\b' + n + r'\(', source, re.M))
body = body.replace('/* ACTUAL HELPERS */', helpers)
for name in ['exynos_mbox_send_data', 'exynos_mbox_of_xlate', 'exynos_mbox_probe']:
    body = body.replace(f'/* ACTUAL {name} */', function(name))
ops = re.search(r'^static const struct mbox_chan_ops exynos_mbox_chan_ops = \{.*?^\};',
                source, re.M | re.S).group()
body = body.replace('/* ACTUAL OPS */', ops)
output = Path(sys.argv[sys.argv.index('--output-dir') + 1]) if '--output-dir' in sys.argv else None
if output:
    output.mkdir(parents=True, exist_ok=False)
with nullcontext(str(output)) if output else tempfile.TemporaryDirectory(prefix='exynos-mbox-') as tmp:
    c = Path(tmp) / 'actual.c'
    binary = Path(tmp) / 'actual'
    c.write_text(body)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function',
                    '-Wno-sign-compare',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
