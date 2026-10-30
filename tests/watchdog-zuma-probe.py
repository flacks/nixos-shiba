"""Actual Zuma probe/adoption with an immediate watchdog-core callback.

OF/clock/devres acquisition APIs are faultable host boundaries. This does not
run the real watchdog worker, secure firmware, CCF, or devres destruction.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / 'drivers/watchdog/s3c2410_wdt.c').read_text()

def function(name):
    match = re.search(r'static int ' + name + r'\(', source)
    assert match, name
    start = match.start(); end = source.index('{', start) + 1; depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}'); end += 1
    return source[start:end]

fixture = Path(__file__).with_suffix('.c').read_text()
assert fixture.count('/* ACTUAL_SOURCE */') == 1
with tempfile.TemporaryDirectory(prefix='shiba-zuma-probe-') as directory:
    c = Path(directory) / 'test.c'; exe = Path(directory) / 'test'
    functions = '\n'.join(function(name) for name in
                          ['s3c2410wdt_keepalive', 's3c2410wdt_adopt_zuma', 's3c2410wdt_probe'])
    c.write_text(fixture.replace('/* ACTUAL_SOURCE */', functions))
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-misleading-indentation',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
