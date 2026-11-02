"""Reconstruct the actual Mobile task/module and test explicit static linking."""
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
patch = repo / 'patches/mobile-static-network.patch'
header = args.ruby.read_bytes()[:20]
if header[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', header, 18)[0] != 62:
    raise SystemExit('Use native x86_64 Ruby for host model tests')
for line in patch.read_text().splitlines():
    if line.startswith('+') and not line.startswith('+++') and line[1:].rstrip(' \t') != line[1:]:
        raise SystemExit('Added Mobile source has trailing whitespace')
with tempfile.TemporaryDirectory(prefix='shiba-mobile-static-network-') as tmp:
    source = Path(tmp)
    for name in ('modules/initrd-network.nix', 'modules/stage-1/tasks/dhcpd-task.rb'):
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.mobile_source / name, target)
    subprocess.run(['rtk', 'proxy', 'patch', '--batch', '--forward', '--fuzz=0', '-p1', '-i', str(patch)],
                   cwd=source, check=True, capture_output=True)
    subprocess.run(['rtk', 'proxy', str(args.ruby), str(repo / 'tests/mobile-static-network.rb'), str(source)],
                   check=True)
    expression = 'import ' + str(repo / 'tests/mobile-static-network.nix') + \
        ' { nixpkgs = builtins.toPath ' + json.dumps(str(args.nixpkgs)) + \
        '; mobileSource = builtins.toPath ' + json.dumps(str(source)) + '; }'
    result = subprocess.run(['rtk', 'proxy', 'nix', 'eval', '--offline', '--impure',
                             '--option', 'allow-import-from-derivation', 'false', '--json',
                             '--expr', expression], capture_output=True, check=True)
    modules = json.loads(result.stdout)
    if not modules['hasOptions']:
        raise SystemExit('Explicit interface/netmask/DHCP Nix controls missing')
    legacy = dict(enable=True, IP='172.16.42.1', hostIP='172.16.42.2',
                  interface=None, netmask=None, dhcp=dict(enable=True))
    explicit = dict(enable=True, IP='172.16.88.2', hostIP='172.16.88.1',
                    interface='usb0', netmask='255.255.255.252', dhcp=dict(enable=False))
    if modules['legacy']['networking'] != legacy or modules['explicit']['networking'] != explicit:
        raise SystemExit('Legacy or explicit network options changed')
    if modules['explicit']['exported']['boot']['networking'] != explicit or \
            modules['legacy']['exported']['boot']['networking'] != legacy:
        raise SystemExit('Actual bootConfig does not carry the selected policy')
    if len(modules['explicit']['tasks']) != 1 or modules['disabled']['tasks'] or modules['disabled']['exported']:
        raise SystemExit('Task enable boundary changed')
    if modules['pathInterfaceAccepted'] or modules['emptyInterfaceAccepted']:
        raise SystemExit('Unsafe explicit interface name admitted')
    print('PASS actual Nix options and bootConfig exports, disabled task and invalid interface refusal')
