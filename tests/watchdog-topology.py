"""Run the real early watchdog adapter against faultable OF/changeset APIs."""
from pathlib import Path
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
path = kernel / 'drivers/soc/samsung/shiba-watchdog-core.c'
source = path.read_text() if path.exists() else (
    'static int shiba_watchdog_core_init(void){return 0;}\n'
    'static int shiba_watchdog_core_cleanup(void){return 0;}')
source = '\n'.join(line for line in source.splitlines() if not line.startswith('#include'))
fixture = Path(__file__).with_suffix('.c').read_text()
assert fixture.count('/* ACTUAL_SOURCE */') == 1
with tempfile.TemporaryDirectory(prefix='shiba-watchdog-topology-') as directory:
    c = Path(directory) / 'test.c'; exe = Path(directory) / 'test'
    c.write_text(fixture.replace('/* ACTUAL_SOURCE */', source))
    for ram, usb in ((0, 1), (1, 0), (1, 1)):
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-function', '-Wno-unused-parameter', '-Wno-misleading-indentation',
                        '-Wno-sign-compare', '-fsanitize=undefined', '-fno-sanitize-recover=all',
                        f'-DCONFIG_SHIBA_RAM_S2IDLE_TEST={ram}',
                        f'-DCONFIG_SHIBA_USB_HANDOFF={usb}', str(c), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
