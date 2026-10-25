#!/usr/bin/env python3
"""Run the actual Zuma provider and generic-PHY lifecycle under UBSan."""
from pathlib import Path
import json
import os
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
driver = root / 'drivers/phy/samsung/phy-zuma-eusb2.c'
if not driver.exists():
    print(json.dumps(dict(passed=False, reason='Zuma eUSB2 provider is absent')))
    raise SystemExit(1)


def function(text, name):
    start = re.search(r'^int ' + name + r'\(', text, re.M).start()
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


core = (root / 'drivers/phy/phy-core.c').read_text()
source = re.sub(r'^#include <linux/[^>]+>\n', '', driver.read_text(), flags=re.M)
body = Path(__file__).with_suffix('.c').read_text().replace('/* ACTUAL_DRIVER */', source)
body = body.replace('/* ACTUAL_CORE */', '\n'.join(function(core, n) for n in
                    ('phy_init', 'phy_exit', 'phy_power_on', 'phy_power_off')))
with tempfile.TemporaryDirectory(prefix='zuma-eusb2-') as folder:
    c = Path(folder) / 'actual-driver.c'
    binary = Path(folder) / 'actual-driver'
    c.write_text(body)
    subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
