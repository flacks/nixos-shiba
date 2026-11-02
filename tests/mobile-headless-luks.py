"""Reconstruct the pinned Mobile patch and execute its actual Ruby code."""
from pathlib import Path
import argparse
import json
import shutil
import struct
import subprocess
import tempfile

p = argparse.ArgumentParser()
p.add_argument('--mobile-source', type=Path, required=True)
p.add_argument('--ruby', type=Path, required=True)
p.add_argument('--nixpkgs', type=Path, required=True)
args = p.parse_args()
repo = Path(__file__).resolve().parents[1]
patch = repo / 'patches/mobile-headless-luks.patch'
# Blank unified-diff context contains a required leading space. Check added
# source lines rather than mistaking that patch syntax for source whitespace.
for line in patch.read_text().splitlines():
    if line.startswith('+') and not line.startswith('+++') and line[1:].rstrip(' \t') != line[1:]:
        raise SystemExit('Added Mobile source has trailing whitespace')
header = args.ruby.read_bytes()[:20]
if header[:4] != b'\x7fELF' or struct.unpack_from('<H', header, 18)[0] != 62:
    raise SystemExit('Use a native x86_64 Ruby for these host model tests')
files = (
    'boot/init/tasks/luks.rb', 'boot/init/tasks/splash.rb',
    'modules/luks.nix', 'modules/initrd-boot-gui.nix', 'modules/initrd-ssh.nix',
    'boot/overlay/default.nix',
)
with tempfile.TemporaryDirectory(prefix='shiba-headless-luks-') as tmp:
    source = Path(tmp)
    for name in files:
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.mobile_source / name, target)
    subprocess.run(['rtk', 'proxy', 'patch', '--batch', '--forward', '--fuzz=0',
                    '-p1', '-i', str(patch)],
                   cwd=source, check=True, capture_output=True)
    for test in ('mobile-headless-luks.rb', 'mobile-headless-unlock.rb',
                 'mobile-headless-splash.rb'):
        result = subprocess.run(['rtk', 'proxy', str(args.ruby),
                                 str(repo / 'tests' / test), str(source)])
        if result.returncode:
            raise SystemExit(result.returncode)
    main = source / 'boot/luks-unlock/main.rb'
    if not main.is_file():
        raise SystemExit('SSH unlock terminal entrypoint is missing')
    probe = subprocess.run(['rtk', 'proxy', str(args.ruby), str(main), 'mobile-root'],
                           input=b'privacy-fixture', capture_output=True)
    if probe.returncode != 1 or b'terminal' not in probe.stderr.lower() or \
            b'privacy-fixture' in probe.stdout + probe.stderr:
        raise SystemExit('Non-terminal unlock was not refused before reading input')
    print('PASS SSH unlock entrypoint refuses non-terminal input')
    expression = 'import ' + str(repo / 'tests/mobile-headless-modules.nix') + \
        ' { nixpkgs = builtins.toPath ' + json.dumps(str(args.nixpkgs)) + \
        '; mobileSource = builtins.toPath ' + json.dumps(str(source)) + '; }'
    result = subprocess.run(['rtk', 'proxy', 'nix', 'eval', '--offline', '--impure', '--json',
                             '--expr', expression], capture_output=True)
    if result.returncode:
        print(result.stderr.decode(errors='replace'))
        raise SystemExit(result.returncode)
    modules = json.loads(result.stdout)
    if not modules['hasPasswordInput']:
        raise SystemExit('Headless LUKS Nix option is missing')
    if modules['legacy']['failures'] or modules['legacy']['mode'] != 'gui':
        raise SystemExit('Legacy GUI module behavior changed')
    if modules['valid']['failures'] or modules['valid']['mode'] != 'ssh':
        raise SystemExit('Authenticated headless LUKS module configuration rejected')
    if not {'/bin/mobile-luks-unlock', '/applets/boot-luks-unlock.mrb'} <= \
            set(modules['valid']['paths']):
        raise SystemExit('Headless unlock commands missing from stage1 contents')
    for name in ('noSsh', 'noKeys', 'unauthenticated', 'guiOn'):
        if not modules[name]['failures']:
            raise SystemExit('Unsafe headless module case admitted: ' + name)
    if not modules['hasApplet'] or not modules['appletIsFunction']:
        raise SystemExit('Headless unlock applet is missing from the actual boot package namespace')
    print('PASS actual Nix modules preserve GUI and require authenticated headless SSH')
