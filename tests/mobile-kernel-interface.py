"""Evaluate the real pinned NixOS kernel override boundary without realization."""
from pathlib import Path
import json
import subprocess

repo=Path(__file__).resolve().parents[1]
adapter=repo/'pkgs/kernel-mobile'
if not (adapter/'default.nix').is_file():
    raise SystemExit('Mobile kernel package interface is missing')
expr='import '+str(repo/'tests/mobile-kernel-interface.nix')+' { nixpkgs = /nix/store/q2n6j7zr3dj0487amp5r11rail9bcmgn-source; repository = /home/jean/Sources/nixos-shiba; adapter = '+str(adapter)+'; }'
r=subprocess.run(['rtk','proxy','nix','eval','--offline','--impure','--json',
                  '--option','allow-import-from-derivation','false','--expr',expr],capture_output=True,text=True)
if r.returncode:
    print(r.stderr)
    raise SystemExit(r.returncode)
value=json.loads(r.stdout)
expected={}
for line in (adapter/'normalized.config').read_text().splitlines():
    if line.startswith('CONFIG_'):
        name,separator,setting=line.partition('=')
        if separator:expected[name]=setting
    elif line.startswith('# CONFIG_') and line.endswith(' is not set'):
        expected[line[2:-len(' is not set')]]='n'
actual=value.pop('configValues')
raw_config=value.pop('rawConfigFile')
if raw_config!=(adapter/'normalized.config').read_text():
    raise SystemExit('NixOS raw kernel config file differs from the normalized consumer metadata')
value['configFileBytes']=len(raw_config.encode())
if actual!=expected:
    missing=sorted(set(expected)-set(actual))
    changed=sorted(name for name in expected if name in actual and actual[name]!=expected[name])
    raise SystemExit('Actual normalized config metadata mismatch: '+repr({'missing':missing,'changed':changed}))
value['configSymbolCount']=len(expected)
determinism=value['determinism']
reference=determinism['reference']
if reference is None or determinism['noSelfRpath']!='1' or reference['noSelfRpath']!='1' or \
        determinism['seed']!=determinism['originalOut'] or reference['seed']!=determinism['originalOut'] or \
        reference['drv'] in (value['drv'],value['originalDrv']):
    raise SystemExit('Kernel reference/adapter must remove self-RPATH and use the same explicit original-profile compiler seed')
if value['system']!='aarch64-linux' or value['stdenvSystem']!='aarch64-linux' or value['file']!='Image' or \
        value['modDirVersion']!='7.3.0-rc7-shiba-stage2-ro1' or value['features']!={} or \
        value['kernelOlder72'] or not value['kernelAtLeast72'] or value['isLTS'] or value['isZen']:
    raise SystemExit('Mobile kernel metadata does not match the qualified profile')
for name in ('normalOverridePreserved','nixosOverridePreserved','rejectsFeatures','rejectsPatches','rejectsSeed'):
    if not value[name]:raise SystemExit('Kernel override boundary failed: '+name)
if value['drv']==value['originalDrv']:
    raise SystemExit('New module metadata must have its own derivation identity')
if value['deviceTreeEnabled'] or value['nixosAssertionFailures']:
    raise SystemExit('Actual pinned NixOS assertions/options reject the kernel interface')
if not any('BLK_DEV_BSG' in message for message in value['incompatibleFailures']):
    raise SystemExit('Kernel features metadata bypassed an incompatible actual NixOS requirement')
if not value['erasedFailures']:
    raise SystemExit('Kernel requirement erasure bypassed the explicit consumer validation')
if not all(value['actualConfig'].values()):
    raise SystemExit('Normalized config metadata/helpers do not represent the actual fixed profile')
if value['fontRequiredFailures'] or not any('FONT_8x16' in message for message in value['fontDisabledFailures']):
    raise SystemExit('Mixed-case actual Kconfig symbol has incorrect consumer predicate behavior')
print('PASS real pinned NixOS kernel override preserves supported defaults and refuses unbuilt changes')
print(json.dumps(value,sort_keys=True))
