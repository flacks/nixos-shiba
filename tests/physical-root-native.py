"""Run physical-root controls with native ARM MRuby and selected BusyBox.

Use private user/PID/mount namespaces and an exclusively owned bounded user
service for every case. Sparse-file metadata I/O, children and deadlines are
real. Block/sysfs/mount identities and the grant effect remain explicit models.
No phone operation, block-device creation or kernel realization is involved.
"""

from pathlib import Path
import argparse
import ast
import base64
import hashlib
import importlib
import json
import runpy
import struct
import subprocess
import sys


REMOTE = r'''
from pathlib import Path
import base64,hashlib,json,os,platform,shutil,subprocess,tempfile,time,uuid
p=json.loads(base64.b64decode(__PHYSICAL_ROOT_INPUT__))
assert platform.machine()=='aarch64'
for item in p['runtime'].values():
 assert hashlib.sha256(Path(item['path']).read_bytes()).hexdigest()==item['sha256']
exec(p['retirement'],globals())
python=os.path.realpath('/proc/self/exe')
unshare=os.path.realpath(shutil.which('unshare'))
root=Path(tempfile.mkdtemp(prefix='shiba-physical-root-native-',dir='/dev/shm'));root.chmod(0o700)
results=[];cleanup_safe=True
task_cases=['valid','bad-digest','changed-copy','wrong-device','wrong-release','existing-directory','hash-failed','hash-timeout','old-layout']
generation_cases=['valid','unverified','linear-mapper','wrong-mapper','wrong-slave','extra-slave','wrong-mount-device','read-only-mount','wrong-filesystem','writable-init','nonexecutable-init','writable-marker','valid-high-minor','wrong-partition-node','wrong-label','bad-partition-number']
def write(path,data,mode=0o600):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data if isinstance(data,bytes) else data.encode());path.chmod(mode)
def task_fixture(home,mode):
 (home/'run').mkdir()
 fields={'sda/dev':'8:0\n','sda/size':'499490816\n','sda/queue/logical_block_size':'4096\n','sda/ro':'1\n',
         'sda35/ro':'1\n','sda/device/scsi_disk/0:0:0:0/shiba_root_write':'0\n'}
 for name,value in fields.items():
  if mode!='old-layout' or name!='sda35/ro':write(home/'sys/class/block'/name,value)
 prefix='original-' if mode=='old-layout' else ''
 primary=bytearray(base64.b64decode(p['metadata'][prefix+'primary']))
 if mode=='changed-copy':primary[8192]^=1
 with (home/'disk').open('wb') as file:
  file.truncate(62436352*4096);file.write(primary);file.seek(62436347*4096);file.write(base64.b64decode(p['metadata'][prefix+'backup']))
 if mode=='existing-directory':write(home/'run/shiba-physical-root/sentinel','preserve')
 if mode in ['hash-failed','hash-timeout']:
  busybox=p['runtime']['busybox']['path']
  write(home/'hash-probe','#!'+busybox+' sh\n'+('exec '+busybox+' sleep 30\n' if mode=='hash-timeout' else 'exit 7\n'),0o555)
def generation_fixture(home,mode):
 generation='/nix/store/'+'a'*32+'-nixos-system-shiba-test'
 fields={'sys/class/block/dm-0/dm/name':'mobile-root\n','sys/class/block/dm-0/dm/uuid':('LINEAR\n' if mode=='linear-mapper' else 'CRYPT-LUKS2-'+'b'*32+'-mobile-root\n'),
         'sys/class/block/sda35/dev':('259:37\nextra\n' if mode=='bad-partition-number' else '259:'+('65537' if mode=='valid-high-minor' else '37')+'\n'),'dev/mapper/mobile-root':'','dev/dm-0':'','dev/sda35':'',
         'mnt'+generation+'/init':'#!/bin/sh','mnt'+generation+'/shiba-watchdog-handoff.json':'{}'}
 for name,value in fields.items():write(home/name,value,0o555)
 slave=home/'sys/class/block/dm-0/slaves'
 (slave/('sda34' if mode=='wrong-slave' else 'sda35')).mkdir(parents=True)
 if mode=='extra-slave':(slave/'sda34').mkdir()
 label=home/'dev/disk/by-partlabel';label.mkdir(parents=True);(label/'nixos-root').symlink_to('../../dm-0' if mode=='wrong-label' else '../../sda35')
 profiles=home/'mnt/nix/var/nix/profiles';profiles.mkdir(parents=True)
 (profiles/'system').symlink_to('system-1-link');(profiles/'system-1-link').symlink_to(generation)
 if mode=='writable-init':(home/('mnt'+generation+'/init')).chmod(0o755)
 if mode=='nonexecutable-init':(home/('mnt'+generation+'/init')).chmod(0o444)
 if mode=='writable-marker':(home/('mnt'+generation+'/shiba-watchdog-handoff.json')).chmod(0o644)
 (home/('mnt'+generation)).chmod(0o555)
try:
 tools=root/'tools';tools.mkdir()
 for name in ['dd','sha256sum','cat']:
  (tools/name).symlink_to(p['runtime']['busybox']['path'])
 bytecodes={}
 for kind in ['task','generation']:
  source=root/(kind+'.rb');source.write_text(p['code'][kind]);bytecode=root/(kind+'.mrb')
  r=subprocess.run([p['runtime']['compiler']['path'],'-o',str(bytecode),str(source)],capture_output=True,text=True,timeout=20)
  results.append(dict(name='compile-'+kind,exit=r.returncode,stdout=r.stdout,stderr=r.stderr))
  if r.returncode:break
  bytecodes[kind]=bytecode
 if len(bytecodes)==2:
  for kind,cases in [('task',task_cases),('generation',generation_cases)]:
   for mode in cases:
    home=root/(kind+'-'+mode);home.mkdir(mode=0o700)
    (task_fixture if kind=='task' else generation_fixture)(home,mode)
    settings={'SHIBA_NATIVE_FIXTURE':str(home),'SHIBA_NATIVE_CASE':mode,'SHIBA_NATIVE_DIGEST':p['digest'],
              'SHIBA_NATIVE_TOOLS':str(tools)}
    entry=root/(kind+'-'+mode+'-pid1.py')
    entry.write_text('import os,signal\nassert os.getpid()==1\nsignal.signal(signal.SIGCHLD,signal.SIG_DFL)\n'
      +('os.environ["LD_LIBRARY_PATH"]='+repr(p['libraries'])+'\n' if p.get('libraries') else '')
      +'os.execv('+repr(p['runtime']['loader']['path'])+','+repr([p['runtime']['loader']['path'],str(bytecodes[kind])])+')\n')
    namespace=[unshare,'--user','--map-root-user','--pid','--fork','--kill-child=KILL','--mount-proc',python,'-B',str(entry)]
    worker='import os;os.environ.update('+repr(settings)+');os.execv('+repr(unshare)+','+repr(namespace)+')'
    unit='shiba-physical-root-probe-'+uuid.uuid4().hex+'.service'
    command=[shutil.which('systemd-run'),'--user','--quiet','--pipe','--wait','--collect','--unit',unit,
             '-p','Delegate=yes','-p','RuntimeMaxSec=20s','-p','TimeoutStopSec=5s',python,'-B','-c',worker]
    try:
     r=subprocess.run(command,capture_output=True,text=True,timeout=35,start_new_session=True)
     results.append(dict(name=kind+'-'+mode,exit=r.returncode,stdout=r.stdout,stderr=r.stderr))
    except subprocess.TimeoutExpired as error:
     results.append(dict(name=kind+'-'+mode,exit='timeout',stdout=str(error.stdout),stderr=str(error.stderr)))
    finally:
     retirement=retire_unit(unit);cleanup_safe=cleanup_safe and retirement['retired'];results[-1]['unit_retirement']=retirement
    if not cleanup_safe or results[-1]['exit']!=0:break
   if not cleanup_safe or results[-1]['exit']!=0:break
finally:
 if cleanup_safe:
  for directory,dirs,files in os.walk(root):
   Path(directory).chmod(0o700)
  shutil.rmtree(root)
accepted=cleanup_safe and len(results)==2+len(task_cases)+len(generation_cases) and all(item['exit']==0 for item in results)
print(json.dumps(dict(accepted=accepted,architecture=platform.machine(),results=results,
 temporary_tree_retired=cleanup_safe,retained_fixture=None if cleanup_safe else str(root),
 scope='Actual native ARM MRuby namespace PID 1, selected BusyBox helpers, sparse-file direct metadata reads, hashing, owned child deadlines/reaping and rooted generation resolver. Modeled block/sysfs/mount identities and grant effect. No physical UFS, LUKS or watchdog operation.')))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipt', type=Path)
    parser.add_argument('--mobile-source', type=Path, required=True)
    parser.add_argument('--compiler', type=Path, required=True)
    parser.add_argument('--loader', type=Path, required=True)
    parser.add_argument('--busybox', type=Path, required=True)
    parser.add_argument('--libraries', type=Path)
    args = parser.parse_args()
    if args.receipt.exists():
        raise SystemExit('Choose a fresh receipt name')
    repo = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(repo / 'tools'))
    sys.dont_write_bytecode = True
    fixture = runpy.run_path(str(repo / 'tests/storage-gpt-captured.py'))['CapturedFormatTests']()
    original_primary, original_backup = fixture.copies()
    inventory = json.loads((repo / 'tests/fixtures/shiba-storage-256gb.json').read_bytes())
    primary, backup, unused = importlib.import_module('shiba_storage_expand').propose_expansion(
        original_primary, original_backup, inventory['inventory'], inventory['assessment'], 32,
        'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
    metadata = {name: base64.b64encode(data).decode() for name, data in {
        'primary': primary, 'backup': backup, 'original-primary': original_primary,
        'original-backup': original_backup}.items()}
    digest = importlib.import_module('shiba_physical_root_layout').layout_fingerprint(primary, backup)
    task = (repo / 'modules/stage-1/tasks/shiba-physical-root-task.rb').read_text()
    switch = (args.mobile_source / 'boot/init/tasks/switch_root.rb').read_text()
    file_helpers = (args.mobile_source / 'boot/lib/00-monkey_patches/file.rb').read_text()
    code = {}
    for kind in ['task', 'generation']:
        source = (repo / ('tests/physical-root-' + kind + '.rb')).read_text()
        assert source.count('  load TASK\n') == 1
        source = source.replace('  load TASK\n', task + '\n')
        if kind == 'generation':
            assert source.count('  load SWITCH_ROOT\n') == 1
            source = source.replace('  load SWITCH_ROOT\n', switch + '\n')
        code[kind] = 'raise "Native PID 1 required" unless Process.pid == 1\n' + file_helpers + '\n' + source + \
            '\nraise "Unexpected native task children" unless File.read("/proc/1/task/1/children").strip.empty?\n'
    previous = repo / 'tests/mobile-device-ssh-native.py'
    tree = ast.parse(previous.read_text())
    remote = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == 'REMOTE' for target in node.targets))
    function = next(node for node in ast.parse(remote).body if isinstance(node, ast.FunctionDef) and node.name == 'retire_unit')
    runtime = {}
    for name, path in {'compiler': args.compiler, 'loader': args.loader, 'busybox': args.busybox}.items():
        data = path.read_bytes()
        assert data[:4] == b'\x7fELF' and struct.unpack_from('<H', data, 18)[0] == 183, name
        runtime[name] = dict(path=str(path.resolve()), sha256=hashlib.sha256(data).hexdigest())
    payload = dict(code=code, metadata=metadata, digest=digest, runtime=runtime,
        libraries=str(args.libraries.resolve()) if args.libraries else None,
        retirement=ast.get_source_segment(remote, function))
    remote = REMOTE.replace('__PHYSICAL_ROOT_INPUT__', repr(base64.b64encode(json.dumps(payload).encode()).decode()))
    ast.parse(remote)
    command = ['rtk', 'proxy', 'ssh', '-T', '-p2222', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
        'pyrocene', '/nix/store/3inr3nxzqarhb9rh1z7s2s20j8c0395h-python3-3.14.7/bin/python3 -B -']
    result = subprocess.run(command, input=remote, capture_output=True, text=True, timeout=900)
    record = dict(exit=result.returncode, stdout=result.stdout, stderr=result.stderr, runtime=runtime,
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        code_sha256={name: hashlib.sha256(data.encode()).hexdigest() for name, data in code.items()},
        retirement_source_sha256=hashlib.sha256(previous.read_bytes()).hexdigest(), kernel_realizations=0, phone_mutations=0)
    with args.receipt.open('x') as output:
        json.dump(record, output, indent=2)
        output.write('\n')
    accepted = result.returncode == 0 and json.loads(result.stdout)['accepted']
    print(json.dumps(dict(accepted=accepted, receipt=str(args.receipt))))
    if not accepted:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
