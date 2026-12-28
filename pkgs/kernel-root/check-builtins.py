"""Check the root kernel against its reference and real native built-in lookups.

Keep the qualified read-only checker unchanged. This validator uses the same
measured system consumers with the separate persistent-root release identity.
"""
from pathlib import Path
import argparse
import hashlib
import itertools
import json
import platform
import re
import struct
import subprocess

p=argparse.ArgumentParser()
p.add_argument('--kernel',type=Path,required=True)
p.add_argument('--baseline',type=Path,required=True)
p.add_argument('--kmod',type=Path,required=True)
p.add_argument('--expected-config',type=Path,required=True)
p.add_argument('--stable-handheld',action='store_true')
args=p.parse_args()
if (args.kernel/'config').read_bytes()!=args.expected_config.read_bytes():
    raise SystemExit('Consumer config metadata differs from the actual normalized build')
for name in ('Image','vmlinux','System.map','config','kernelrelease'):
    if (args.kernel/name).read_bytes()!=(args.baseline/name).read_bytes():
        raise SystemExit('Mobile kernel changed the deterministic reference '+name)
if b'/nix/store/' in (args.kernel/'Image').read_bytes():
    raise SystemExit('The fixed Mobile Image must not embed a build-output library path')
config=(args.kernel/'config').read_text().splitlines()
if '# CONFIG_MODULES is not set' not in config:
    raise SystemExit('Empty modules.order requires an actual nonmodular kernel')
release=(args.kernel/'kernelrelease').read_text()
expected_release = '7.3.11' if args.stable_handheld else '7.3.0-rc7'
if release != expected_release + '-shiba-mobile-root1\n':
    raise SystemExit('Unexpected actual kernel release')
symbols = (args.kernel/'System.map').read_text()
for name in ('shiba_ufs_root_write_enabled', 'shiba_root_write_store'):
    if not re.search(r'^[0-9a-f]+ [Tt] ' + name + r'$', symbols, re.MULTILINE):
        raise SystemExit('The root write policy is absent from the linked kernel: ' + name)
root=args.kernel/'lib/modules'/release.strip()
if (root/'modules.order').read_bytes():
    raise SystemExit('Nonmodular kernel must have no loadable module order')
raw=(root/'modules.builtin.modinfo').read_bytes()
if not raw or raw[-1:]!=b'\0':
    raise SystemExit('Incomplete genuine built-in metadata')
records=raw[:-1].split(b'\0')
files=[]
for record in records:
    head,separator,value=record.partition(b'=')
    if not separator or b'.' not in head:
        raise SystemExit('Malformed built-in modinfo record')
    if head.endswith(b'.file'):
        files.extend(value.decode('ascii').split())
expected=['kernel/'+name+'.ko' for name,_ in itertools.groupby(files)]
actual=(root/'modules.builtin').read_text().splitlines()
if not actual or actual!=expected:
    raise SystemExit('Built-in table does not match the actual Kbuild modinfo file records')
binary=args.kmod.resolve().read_bytes()
machine={'x86_64':62,'aarch64':183}.get(platform.machine())
if binary[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',binary,18)[0]!=machine:
    raise SystemExit('Use a native kmod executable for read-only lookup')
checks={}
for name in ('loop','dm_mod','dm_crypt','ext4','configfs','libcomposite','usb_f_rndis','u_ether',
             'nf_tables','nf_conntrack','nft_ct','nft_compat','xt_conntrack','xt_pkttype',
             'sd_mod','ufshcd_core','ufs_exynos','phy_exynos_ufs'):
    command=[str(args.kmod),'--config','/dev/null','--dry-run','--show-depends','--dirname',str(args.kernel),
             '--set-version',release.strip(),name]
    result=subprocess.run(command,capture_output=True,text=True,timeout=10)
    lines=result.stdout.splitlines()
    if result.returncode or not lines or any(line.split()[0]!='builtin' for line in lines):
        raise SystemExit('Built-in lookup failed: '+name+' '+result.stdout+result.stderr)
    checks[name]=dict(command=command,exit=result.returncode,stdout=result.stdout,stderr=result.stderr)
record=dict(accepted=True,release=release.strip(),builtin_count=len(actual),
            modinfo_sha256=hashlib.sha256(raw).hexdigest(),checks=checks,
            config_sha256=hashlib.sha256((args.kernel/'config').read_bytes()).hexdigest(),
            baseline=str(args.baseline),image_sha256=hashlib.sha256((args.kernel/'Image').read_bytes()).hexdigest(),
            scope='Genuine Kbuild metadata, exact no-self-RPATH reference identity and native kmod dry-run only; no module load or phone')
with (args.kernel/'builtin-checks.json').open('x') as output:
    json.dump(record,output,indent=2);output.write('\n')
print('PASS root policy symbols, actual Image/config/release identity and eighteen native built-in driver lookups')
