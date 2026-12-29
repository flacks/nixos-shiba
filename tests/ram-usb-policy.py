"""Exercise idle and Gadget Zero controller policies with faultable PM callbacks."""
from pathlib import Path
import subprocess
import sys
import tempfile

driver = Path(sys.argv[1]) / 'drivers/usb/dwc3'
policy = (driver / 'shiba-ram.h').read_text()
fixture = Path(__file__).with_suffix('.c').read_text()
with tempfile.TemporaryDirectory(prefix='shiba-ram-usb-') as directory:
    test = Path(directory) / 'test'
    source = fixture.replace('/* ACTUAL_SOURCE */', '\n'.join(
        line for line in policy.splitlines() if not line.startswith('#include')))
    profiles = [[]]
    if 'CONFIG_SHIBA_RAM_USB_LOOPBACK' in policy:
        profiles.append(['-DCONFIG_SHIBA_RAM_USB_LOOPBACK=1'])
    for flags in profiles:
        subprocess.run(['cc', *flags, '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                        '-fno-sanitize-recover=all', '-x', 'c', '-', '-o', str(test)],
                       input=source, text=True, check=True)
        subprocess.run([str(test)], check=True)
