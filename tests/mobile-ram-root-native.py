"""Actual ARM MRuby RAM-delivery task with namespace PID1 and private tmpfs.

SSH upload/cryptsetup are modeled. File operations, JSON, SHA/ln helpers,
descriptor passing, child ownership and generation resolution execute natively.
Each namespace lives in an exclusive temporary user unit with verified cleanup.
"""
from pathlib import Path
import argparse
import ast
import base64
import hashlib
import json
import subprocess


PRODUCER = r'''
from pathlib import Path
import hashlib,json,os,subprocess,time
root=Path('/run/shiba-ram-root');deadline=time.monotonic()+5
while not (root/'ready.json').exists():
 if time.monotonic()>=deadline:raise RuntimeError('Readiness absent')
 time.sleep(0.01)
ready=json.loads((root/'ready.json').read_text())
data=b'LUKS\xba\xbe\0\2'+b'x'*(4096-8)
mode=os.environ['SHIBA_CASE']
env=dict(os.environ,PATH=os.environ['SHIBA_TOOLS'])
subprocess.run([os.environ['SHIBA_SHELL'],'-c',Path(os.environ['SHIBA_PAYLOAD_SCRIPT']).read_text()],input=data,env=env,check=True)
if mode=='payload-fifo':
 (root/'payload.luks').unlink();os.mkfifo(root/'payload.luks',0o400)
generation='/nix/store/'+'1'*32+'-nixos-system-shiba'
directory=Path('/mnt'+generation);directory.mkdir(parents=True)
init=directory/'init';init.write_text('# fixture init');init.chmod(0o555)
profiles=Path('/mnt/nix/var/nix/profiles');profiles.mkdir(parents=True)
os.symlink(generation,profiles/'system-1-link');os.symlink('system-1-link',profiles/'system')
receipt=dict(protocol=1,attemptId=ready['attemptId'],bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),generation=generation)
if mode=='wrong-attempt':receipt['attemptId']='0'*64
if mode=='bad-hash':receipt['sha256']='0'*64
if mode=='receipt-fifo':
 os.mkfifo(root/'complete.json',0o400)
else:
 subprocess.run([os.environ['SHIBA_SHELL'],'-c',Path(os.environ['SHIBA_COMPLETION_SCRIPT']).read_text()],input=json.dumps(receipt).encode(),env=env,check=True)
'''


PREFIX = r'''
class SingletonTask
  def add_dependency(*args); end
end
module Tasks
  class DropbearSSHD
    def self.instance; self; end
  end
  class ProgressSocket
    def self.instance; self; end
  end
end
module Configuration
  def self.[](name)
    return { "enabled" => true, "maximumBytes" => 1048576, "deliverySeconds" => 5, "hashSeconds" => 1 } if name == "ramRoot"
    nil
  end
end
module System
  def self.which(name)
    return ENV["SHIBA_HANG"] if name == "sha256sum" && ENV["SHIBA_CASE"] == "hash-timeout"
    return ENV["SHIBA_SHA"] if name == "sha256sum"
    return ENV["SHIBA_LN"] if name == "ln"
    raise "Unexpected program"
  end
end
module Progress
  def self.update(*args); end
  def self.send_state; end
end
'''


SUFFIX = r'''
raise "Actual PID1 required" unless Process.pid == 1
producer = Kernel.spawn(ENV["SHIBA_PYTHON"], "-B", ENV["SHIBA_PRODUCER"])
task = Tasks::RamRootDelivery.new
mode = ENV["SHIBA_CASE"]
expected = {
  "wrong-attempt" => "Invalid RAM root completion receipt",
  "bad-hash" => "RAM root ciphertext hash mismatch",
  "receipt-fifo" => "Invalid RAM root file identity",
  "payload-fifo" => "Invalid RAM root file identity",
  "hash-timeout" => "RAM root helper timed out",
}[mode]
refused = false
begin
  task.run
rescue => error
  raise error unless expected && error.to_s.include?(expected)
  refused = true
end
raise "Upload producer not retired" unless Process.wait(producer) == producer && $?.success?
raise "Hash worker not retired" unless task.instance_variable_get(:@worker).nil?
raise "Unexpected live/unreaped task children" unless File.read("/proc/1/task/1/children").strip.empty?
if expected
  raise "Malformed upload accepted or published" unless refused && !File.exist?(Tasks::RamRootDelivery::SOURCE)
  puts "PASS actual ARM PID1 #{mode}: refuses publication and retires all children"
else
root = Tasks::SwitchRoot::NixOSGeneration.new("/nix/var/nix/profiles/system")
task.verify_generation(root)
stat = File.lstat(Tasks::RamRootDelivery::SOURCE)
raise "Invalid published root" unless stat.file? && stat.nlink == 1 && stat.uid == 0 && stat.size == 4096 && (stat.mode & 0222) == 0
raise "Staging alias survived" if File.exist?(Tasks::RamRootDelivery::UPLOAD)
raise "Hash worker not retired" unless task.instance_variable_get(:@worker).nil?
refused = false
begin
  task.verify_generation(Tasks::SwitchRoot::NixOSGeneration.new("/nix/store/" + "2" * 32 + "-nixos-system-shiba"))
rescue => error
  raise error unless error.to_s.include?("RAM root generation mismatch")
  refused = true
end
raise "Mismatched generation accepted" unless refused
puts "PASS actual ARM PID1 verifies/publishes the RAM payload and resolves its generation"
end
'''


REMOTE = r'''
from pathlib import Path
import base64,hashlib,json,os,platform,shutil,subprocess,tempfile,time,uuid
p=json.loads(base64.b64decode(__NATIVE_INPUT_BASE64__));assert platform.machine()=='aarch64'
for name,item in p['runtime'].items():
 assert hashlib.sha256(Path(item['path']).read_bytes()).hexdigest()==item['sha256'],name
exec(p['retirement'],globals())
python=os.path.realpath('/proc/self/exe')
unshare=os.path.realpath(shutil.which('unshare'));mount=str(Path(unshare).with_name('mount'))
tools={}
for name in ['sha256sum','ln']:
 if 'busybox' in p['runtime']:
  tools[name]=str(Path(p['runtime']['busybox']['path']).with_name(name))
 else:
  real=Path(os.path.realpath(shutil.which(name)));tools[name]=str(real.with_name(name))
 assert Path(tools[name]).is_file()
directory=tempfile.mkdtemp(prefix='shiba-ram-task-',dir='/dev/shm');root=Path(directory);root.chmod(0o700)
results=[];cleanup_safe=True
try:
 ruby=root/'probe.rb';ruby.write_text(p['code']);ruby.chmod(0o600)
 bytecode=root/'probe.mrb';producer=root/'producer.py';producer.write_text(p['producer']);producer.chmod(0o600)
 compiled=subprocess.run([p['runtime']['compiler']['path'],'-o',str(bytecode),str(ruby)],capture_output=True,text=True,timeout=20)
 results.append(dict(name='compile',exit=compiled.returncode,stdout=compiled.stdout,stderr=compiled.stderr))
 if not compiled.returncode:
  shell=str(Path(p['runtime']['busybox']['path']).with_name('sh')) if 'busybox' in p['runtime'] else os.path.realpath(shutil.which('sh'))
  payload_script=root/'send-payload.sh';payload_script.write_text(p['payload_script'])
  completion_script=root/'send-completion.sh';completion_script.write_text(p['completion_script'])
  hang=root/'hang';hang.write_text('#!'+python+'\nimport time\ntime.sleep(30)\n');hang.chmod(0o555)
  for mode in ['valid','wrong-attempt','bad-hash','receipt-fifo','payload-fifo','hash-timeout']:
   run=root/('run-'+mode);run.mkdir(mode=0o700);mnt=root/('mnt-'+mode);mnt.mkdir(mode=0o700)
   env=os.environ.copy();env.update(SHIBA_SHA=tools['sha256sum'],SHIBA_LN=tools['ln'],SHIBA_PYTHON=python,SHIBA_PRODUCER=str(producer),
     SHIBA_CASE=mode,SHIBA_HANG=str(hang),SHIBA_SHELL=shell,SHIBA_TOOLS=str(Path(tools['ln']).parent),
     SHIBA_PAYLOAD_SCRIPT=str(payload_script),SHIBA_COMPLETION_SCRIPT=str(completion_script))
   entry=root/('pid1-'+mode+'.py')
   entry.write_text('import os,signal,subprocess\nassert os.getpid()==1\nsignal.signal(signal.SIGCHLD,signal.SIG_DFL)\n'
     +'subprocess.run('+repr([mount,'--bind',str(run),'/run'])+',check=True)\n'
     +'subprocess.run('+repr([mount,'--bind',str(mnt),'/mnt'])+',check=True)\n'
     +'os.execv('+repr(p['runtime']['loader']['path'])+','+repr([p['runtime']['loader']['path'],str(bytecode)])+')\n')
   entry.chmod(0o600)
   namespace=[unshare,'--user','--map-root-user','--pid','--fork','--kill-child=KILL','--mount-proc',python,'-B',str(entry)]
   settings={k:v for k,v in env.items() if k.startswith('SHIBA_')}
   worker='import os;os.environ.update('+repr(settings)+');os.execv('+repr(unshare)+','+repr(namespace)+')'
   unit='shiba-ram-probe-'+uuid.uuid4().hex+'.service'
   command=[shutil.which('systemd-run'),'--user','--quiet','--pipe','--wait','--collect','--unit',unit,'-p','Delegate=yes','-p','RuntimeMaxSec=30s','-p','TimeoutStopSec=5s',python,'-B','-c',worker]
   try:
    r=subprocess.run(command,capture_output=True,text=True,timeout=50,start_new_session=True)
    results.append(dict(name='native-'+mode,exit=r.returncode,stdout=r.stdout,stderr=r.stderr))
   except subprocess.TimeoutExpired as error:
    results.append(dict(name='native-'+mode,exit='timeout',stdout=str(error.stdout),stderr=str(error.stderr)))
   finally:
    retirement=retire_unit(unit);cleanup_safe=cleanup_safe and retirement['retired']
    if len(results)>1:results[-1]['unit_retirement']=retirement
   if not cleanup_safe or results[-1]['exit']:break
finally:
 if cleanup_safe:shutil.rmtree(root)
accepted=cleanup_safe and len(results)==7 and all(x['exit']==0 for x in results) and all(x['stdout'].startswith('PASS ') for x in results[1:])
print(json.dumps(dict(accepted=accepted,results=results,tools=tools,helper_kind='selected-busybox' if 'busybox' in p['runtime'] else 'native-coreutils',temporary_tree_retired=cleanup_safe,retained_fixture=None if cleanup_safe else directory,scope='Actual ARM task/private namespace PID1, tmpfs I/O, selected native helper programs, descriptor passing and rooted generation resolver. Actual sender shell fragments; modeled SSH and cryptsetup. No realized stripped initrd utilities/Dropbear/DM/watchdog/phone proof.')))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('receipt', type=Path)
    parser.add_argument('--busybox', type=Path, help='Selected native BusyBox package output')
    args = parser.parse_args()
    if args.receipt.exists():
        raise SystemExit('Choose a fresh receipt name')
    repo = Path(__file__).resolve().parents[1]
    previous = repo / 'tests/mobile-device-ssh-native.py'
    old = ast.parse(previous.read_text())
    remote = next(ast.literal_eval(n.value) for n in old.body if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == 'REMOTE' for t in n.targets))
    function = next(n for n in ast.parse(remote).body if isinstance(n, ast.FunctionDef) and n.name == 'retire_unit')
    retirement = ast.get_source_segment(remote, function)
    runtime = {}
    for name, path in {'compiler': '/nix/store/384xslnpixc4bmizlhjd11xk9g14x3ia-mruby-2.1.2/bin/mrbc',
                       'loader': '/nix/store/k5rykb9gq90460zml6vj5dxib900v7ib-mobile-nixos-script-loader-0.2.0/bin/loader'}.items():
        runtime[name] = dict(path=path, sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest())
    if args.busybox:
        binary = args.busybox / 'bin/busybox'
        import struct
        data = binary.read_bytes()
        assert data[:4] == b'\x7fELF' and struct.unpack_from('<H', data, 18)[0] == 183
        runtime['busybox'] = dict(path=str(binary), sha256=hashlib.sha256(data).hexdigest())
    files = ['boot/lib/00-monkey_patches/file.rb', 'boot/init/lib/shiba_watchdog.rb',
             'boot/init/tasks/switch_root.rb', 'modules/stage-1/tasks/ram-root-task.rb']
    data = {name: (args.source / name).read_text() for name in files}
    code = PREFIX + '\n' + '\n'.join(data.values()) + '\n' + SUFFIX
    uploader = repo / 'tools/mobile-ram-root-upload.py'
    uploader_tree = ast.parse(uploader.read_text())
    scripts = {n.targets[0].id: ast.literal_eval(n.value) for n in uploader_tree.body
               if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
               and n.targets[0].id in ['SEND_PAYLOAD', 'SEND_COMPLETION']}
    payload = dict(runtime=runtime, code=code, producer=PRODUCER, retirement=retirement,
                   payload_script=scripts['SEND_PAYLOAD'], completion_script=scripts['SEND_COMPLETION'])
    assert REMOTE.count('__NATIVE_INPUT_BASE64__') == 1
    remote = REMOTE.replace('__NATIVE_INPUT_BASE64__', repr(base64.b64encode(json.dumps(payload).encode()).decode()))
    ast.parse(remote)
    command = ['rtk', 'proxy', 'ssh', '-T', '-p2222', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
               'pyrocene', '/nix/store/3inr3nxzqarhb9rh1z7s2s20j8c0395h-python3-3.14.7/bin/python3 -B -']
    result = subprocess.run(command, input=remote, capture_output=True, text=True, timeout=600)
    record = dict(exit=result.returncode, stdout=result.stdout, stderr=result.stderr, runtime=runtime,
                  files={k: hashlib.sha256(v.encode()).hexdigest() for k, v in data.items()},
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  retirement_source_sha256=hashlib.sha256(previous.read_bytes()).hexdigest(),
                  uploader_source_sha256=hashlib.sha256(uploader.read_bytes()).hexdigest(),
                  kernel_realizations=0, phone_mutations=0)
    with args.receipt.open('x') as output:
        json.dump(record, output, indent=2)
        output.write('\n')
    print(json.dumps(record, indent=2))
    if result.returncode or not json.loads(result.stdout)['accepted']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
