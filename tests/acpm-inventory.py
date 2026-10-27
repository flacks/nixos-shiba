#!/usr/bin/env python3
"""Run the inventory's actual C against bounded modeled SRAM, not firmware."""
import argparse
from pathlib import Path
import re
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('kernel', type=Path)
p.add_argument('--output-dir', type=Path, required=True)
p.add_argument('--lifetime', action='store_true')
args = p.parse_args()
source = (args.kernel / 'drivers/soc/samsung/shiba-acpm-inventory.c').read_text()
if not args.lifetime:
    source = source.split('/* Resource lifetime */')[0]
source = re.sub(r'^#include .*\n', '', source, flags=re.M)
template = Path(__file__).with_suffix('.c').read_text()
if args.lifetime:
    template = template.split('/* ACTUAL INVENTORY */')[0] + Path(__file__).with_name('acpm-inventory-lifetime.c').read_text()
body = template.replace('/* ACTUAL INVENTORY */', source)
args.output_dir.mkdir(parents=True, exist_ok=False)
c = args.output_dir / 'actual.c'
c.write_text(body)
binary = args.output_dir / 'actual'
subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                '-Wno-unused-function', '-Wno-unused-parameter',
                '-fsanitize=undefined', '-fno-sanitize-recover=all',
                str(c), '-o', str(binary)], check=True)
subprocess.run([str(binary)], check=True)
