#!/usr/bin/env python3
"""Execute TCPM's VBUS event, init and supply paths with modeled boundaries."""
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
source = (root / 'drivers/usb/typec/tcpm/tcpm.c').read_text()


def function(name):
    match = re.search(r'^(?:static )?[^;\n]*\b' + name + r'\([^;]*?\)\n\{', source, re.M)
    if not match:
        raise SystemExit(f'missing actual function: {name}')
    end = source.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


names = ['tcpm_pd_event_handler', 'tcpm_init']
if 'static int tcpm_read_vbus(' in source:
    names.insert(0, 'tcpm_read_vbus')
    names.insert(0, 'tcpm_set_vbus_status')
policy_only = '--policy-only' in sys.argv
if not policy_only:
    names += ['tcpm_psy_get_present', 'tcpm_psy_get_prop', 'tcpm_unregister_port']
body = Path(__file__).with_suffix('.c').read_text()
body = body.replace('/* ACTUAL_FUNCTIONS */', '\n\n'.join(function(n) for n in names))
props = '' if policy_only else re.search(
    r'static enum power_supply_property tcpm_psy_props\[\] = \{.*?\n\};', source, re.S).group()
body = body.replace('/* ACTUAL_PROPERTIES */', props)
with tempfile.TemporaryDirectory(prefix='shiba-tcpm-vbus-') as folder:
    c = Path(folder) / 'actual.c'
    binary = Path(folder) / 'actual'
    c.write_text(body)
    args = ['-DPOLICY_ONLY'] if policy_only else []
    subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-sign-compare',
                    '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', *args, str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
