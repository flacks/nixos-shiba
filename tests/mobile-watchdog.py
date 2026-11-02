"""Execute the actual reconstructed watchdog source without a real device."""
from pathlib import Path
import argparse
import json
import os
import signal
import shutil
import struct
import subprocess
import tempfile

parser=argparse.ArgumentParser()
parser.add_argument('--mobile-source',type=Path,required=True)
parser.add_argument('--ruby',type=Path,required=True)
parser.add_argument('--nixpkgs',type=Path,required=True)
args=parser.parse_args()
repo=Path(__file__).resolve().parents[1]
header=args.ruby.read_bytes()[:20]
if header[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',header,18)[0]!=62:
    raise SystemExit('Native x86_64 host Ruby required')
patch=repo/'patches/mobile-watchdog.patch'
for line in patch.read_text().splitlines():
    if line.startswith('+') and not line.startswith('+++') and line[1:].rstrip(' \t')!=line[1:]:
        raise SystemExit('Added watchdog source has trailing whitespace')
files=sorted(set([line[6:] for line in patch.read_text().splitlines() if line.startswith('--- a/')]
                 + ['modules/module-list.nix','boot/overlay/default.nix']))
with tempfile.TemporaryDirectory(prefix='shiba-watchdog-') as tmp:
    root=Path(tmp)
    for name in files:
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise SystemExit('Unsafe patch baseline path')
        target=root/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(args.mobile_source/name,target)
    subprocess.run(['rtk','proxy','patch','--batch','--forward','--fuzz=0','-p1','-i',str(patch)],
                   cwd=root,check=True,capture_output=True)
    r=subprocess.run(['rtk','proxy',str(args.ruby),str(repo/'tests/mobile-watchdog-owner.rb'),str(root)])
    if r.returncode:raise SystemExit(r.returncode)
    r=subprocess.run(['rtk','proxy',str(args.ruby),str(repo/'tests/mobile-watchdog-integration.rb'),str(root)])
    if r.returncode:raise SystemExit(r.returncode)
    r=subprocess.run(['rtk','proxy',str(args.ruby),str(repo/'tests/mobile-watchdog-hooks.rb'),str(root)])
    if r.returncode:raise SystemExit(r.returncode)
    luks_probe='''module ShibaWatchdog
      def self.tick; @ticks=(@ticks || 0)+1; end
      def self.ticks; @ticks || 0; end
    end
    load ARGV.shift
    raise 'headless unlock wait blocked watchdog owner' unless ShibaWatchdog.ticks>0
    puts 'PASS actual SSH LUKS wait yields while retaining its unlock policy'
    '''
    r=subprocess.run(['rtk','proxy',str(args.ruby),'-e',luks_probe,
                      str(repo/'tests/mobile-headless-luks.rb'),str(root)])
    if r.returncode:raise SystemExit(r.returncode)
    bridge=root/'boot/watchdog-bridge'
    if not (bridge/'bridge-core.h').is_file():raise SystemExit('Bounded watchdog bridge engine is missing')
    executable=root/'bridge-model'
    r=subprocess.run(['rtk','proxy','cc','-std=gnu11','-Wall','-Wextra','-Werror',
                    '-I',str(bridge),str(repo/'tests/mobile-watchdog-bridge.c'),
                    '-o',str(executable)])
    if r.returncode:raise SystemExit(r.returncode)
    subprocess.run(['rtk','proxy',str(executable)],check=True)
    print('PASS watchdog bridge has a finite monotonic deadline')
    program=bridge/'main.c'
    if not program.is_file():raise SystemExit('Watchdog bridge executable is missing')
    binary=root/'watchdog-bridge'
    r=subprocess.run(['rtk','proxy','cc','-std=gnu11','-Wall','-Wextra','-Werror',
                      str(program),'-o',str(binary)])
    if r.returncode:raise SystemExit(r.returncode)
    r=subprocess.run(['rtk','proxy',str(binary),'bridge'],input=b'not-a-watchdog',capture_output=True,timeout=5)
    if r.returncode!=2:raise SystemExit('Ordinary-process bridge was not refused before device access')
    print('PASS bridge ordinary-process entry refuses before watchdog access')
    executable=root/'bridge-ipc-model'
    r=subprocess.run(['rtk','proxy','cc','-std=gnu11','-Wall','-Wextra','-Werror',
                      '-I',str(bridge),str(repo/'tests/mobile-watchdog-ipc.c'),'-o',str(executable)])
    if r.returncode:raise SystemExit(r.returncode)
    child=subprocess.Popen(['rtk','proxy',str(executable),str(root/'bridge-run')],start_new_session=True)
    try:
        status=child.wait(timeout=20)
    finally:
        try:os.killpg(child.pid,signal.SIGKILL)
        except ProcessLookupError:pass
    if status:raise SystemExit(status)
    print('PASS real Unix/proc/pidfd handoff rejects invalid requests, preserves keepalives and unowned readiness')
    if not (root/'modules/initrd-shiba-watchdog.nix').is_file():
        raise SystemExit('Opt-in Shiba watchdog Nix module is missing')
    expression='import '+str(repo/'tests/mobile-watchdog-modules.nix')+' { nixpkgs = builtins.toPath '+json.dumps(str(args.nixpkgs))+'; mobileSource = builtins.toPath '+json.dumps(str(root))+'; }'
    result=subprocess.run(['rtk','proxy','nix','eval','--offline','--impure','--json','--expr',expression],capture_output=True)
    if result.returncode:
        print(result.stderr.decode(errors='replace'))
        raise SystemExit(result.returncode)
    values=json.loads(result.stdout)
    if not values['registered'] or not values['bootPackage']:
        raise SystemExit('Shiba watchdog module/boot package registration is missing: '+
                         repr({k:values[k] for k in ('registered','bootPackage')}))
    good=values['valid']
    if good['failures'] or good['bootConfig']!={'shibaWatchdog':{'enabled':True}} or not good['utilities']:
        raise SystemExit('Valid Shiba watchdog module configuration rejected')
    if good['manager']!={'WatchdogDevice':'/dev/watchdog0','RuntimeWatchdogSec':'60s','RebootWatchdogSec':'60s','KExecWatchdogSec':'60s'}:
        raise SystemExit('Systemd watchdog policy does not match stage1 ownership')
    marker=good['marker']
    if marker!={'protocol':1,'device':'/dev/watchdog0','timeoutSeconds':60,'bridgeSeconds':300,'bridge':'/fixture/shiba-watchdog-bridge/bin/shiba-watchdog-bridge'}:
        raise SystemExit('Immutable generation marker does not declare the handoff policy')
    if 'shiba-watchdog-handoff.json' not in good['builder'] or good['hook'].strip()!='exec /fixture/shiba-watchdog-bridge/bin/shiba-watchdog-bridge release':
        raise SystemExit('Generation marker/final exec hook is not wired')
    off=values['disabled']
    if off['failures'] or any(off[k] for k in ('manager','hook','bootConfig','utilities','builder','marker')):
        raise SystemExit('Disabled watchdog module changed unrelated configurations')
    for name in ('noStage1','stage0','wrongDevice','rustStage2','lateCommand','noHook','wrongManager'):
        if not values[name]['failures']:raise SystemExit('Unsafe watchdog configuration admitted: '+name)
    print('PASS actual Nix module enforces opt-in device/stages/final hook/systemd policy')
