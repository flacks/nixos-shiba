"""Run the actual SSH task as ARM MRuby PID1 in private Linux namespaces.

Only the launch command and expected executable are adapted to a harmless
Python daemon listening on a private AF_UNIX socket. Task process ownership,
pidfile, /proc identity, signals, waits and deadlines use the actual runtime.
No phone, TCP listener, watchdog, block device or Nix realization is involved.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import json
import struct
import subprocess


DAEMON = r'''
import os,signal,socket,sys,time
path='/run/stage1-sshd/socket'
if sys.argv[1]=='check':
 s=socket.socket(socket.AF_UNIX)
 try:
  s.connect(path); live=True
 except ConnectionRefusedError:
  live=False
 assert live == (sys.argv[2]=='live'), 'Unexpected listener state'
 sys.exit(0)
if sys.argv[1].startswith('scoped-'):
 scope='/sys/fs/cgroup/mobile-stage1-ssh'
 os.mkdir(scope,0o700)
 with open(scope+'/cgroup.procs','w') as f: f.write(str(os.getpid())+'\n')
os.mkdir('/run/stage1-sshd',0o700)
s=socket.socket(socket.AF_UNIX);s.bind(path);s.listen(4)
if os.fork(): os._exit(0)
os.setsid()
signal.signal(signal.SIGTERM,signal.SIG_IGN if sys.argv[1]=='stubborn' else signal.SIG_DFL)
if sys.argv[1].startswith('scoped-'):
 child=os.fork()
 if not child:
  s.close();os.setsid()
  while True: time.sleep(0.1)
 with open('/run/stage1-sshd/session.pid','w') as f: f.write(str(child)+'\n')
time.sleep(0.15)
fd=os.open('/run/stage1-sshd/pid',os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
if sys.argv[1]=='partial-publication': time.sleep(0.2)
os.write(fd,(str(os.getpid())+'\n').encode());os.close(fd)
while True: time.sleep(0.1)
'''


PRELUDE = r'''
class SingletonTask
  def add_dependency(*args); end
end
module Tasks
  class LoginEnvironment
    def self.instance; self; end
  end
end
class Target
  def add_dependency(*args); end
end
Targets = { SwitchRoot: Target.new }
module Configuration
  def self.[](key)
    return { "retireWithCgroup" => ENV["SHIBA_PROBE_CASE"].start_with?("scoped-") } if key == "ssh"
    nil
  end
end
class ProbeLogger
  def debug(*args); end
end
$logger = ProbeLogger.new
'''


EPILOGUE = r'''
module System
  class << self
    alias_method :native_run, :run
    # Logging only: the standalone fixture omits init's shellwords library.
    def prettify_command(*args); "private SSH process probe"; end
    def run(*args)
      if args == ["/stage1-sshd"]
        native_run(ENV["SHIBA_PROBE_PYTHON"], ENV["SHIBA_PROBE_DAEMON"], ENV["SHIBA_PROBE_CASE"])
      else
        native_run(*args)
      end
    end
    def which(name)
      raise "Unexpected program" unless name == "dropbear"
      ENV["SHIBA_PROBE_CASE"] == "wrong-executable" ? ENV["SHIBA_PROBE_LOADER"] : ENV["SHIBA_PROBE_PYTHON"]
    end
    def listener(live)
      native_run(ENV["SHIBA_PROBE_PYTHON"], ENV["SHIBA_PROBE_DAEMON"], "check", live ? "live" : "retired")
    end
  end
end
class << Process
  alias_method :native_kill, :kill
  def kill(signal, pid)
    $signals << [signal, pid]
    native_kill(signal, pid)
  end
end
$signals = []
raise "Probe must execute as actual namespace PID1" unless Process.pid == 1
task = Tasks::DropbearSSHD.new
mode = ENV["SHIBA_PROBE_CASE"]
if mode == "wrong-executable"
  refused = false
  begin
    task.run
  rescue => error
    raise error unless error.to_s.include?("Unexpected stage1 SSH executable")
    refused = true
  end
  raise "Wrong executable accepted/signalled" unless refused && $signals.empty?
  System.listener(true)
  puts "PASS actual PID1 refuses a different executable without signalling"
else
  task.run
  pid = task.instance_variable_get(:@pid)
  System.listener(true)
  if mode == "early-exit" || mode == "scoped-early-exit"
    Process.native_kill(15, pid)
    sleep(0.15)
  end
  task.teardown
  System.listener(false)
  expected = mode.start_with?("scoped-") || mode == "early-exit" ? [] : mode == "stubborn" ? [[15, pid], [9, pid]] : [[15, pid]]
  raise "Unexpected task signals" unless $signals == expected
  task.teardown
  raise "Retired PID signalled twice" unless $signals == expected
  if mode.start_with?("scoped-")
    raise "SSH scope was not removed" if File.exist?(Tasks::DropbearSSHD::SCOPE)
    session = File.read("/run/stage1-sshd/session.pid").to_i
    raise "Session child was not killed/adopted" unless Process.wait(session, Process::WNOHANG) == session
  end
  begin
    Process.wait(pid, Process::WNOHANG)
    raise "Owned child remained unreaped"
  rescue => error
    raise error if error.to_s == "Owned child remained unreaped"
  end
  puts "PASS actual PID1 #{mode}: adopted child reaped and listener retired"
end
'''


REMOTE = r'''
from pathlib import Path
import base64,hashlib,json,os,platform,shutil,subprocess,tempfile,time,uuid
p=json.loads(base64.b64decode(PAYLOAD))
assert platform.machine()=='aarch64'
for name,item in p['files'].items():
 assert hashlib.sha256(Path(item['path']).read_bytes()).hexdigest()==item['sha256'],name
python=os.path.realpath('/proc/self/exe')
unshare=os.path.realpath(shutil.which('unshare'))
mount=str(Path(unshare).with_name('mount'))
assert Path(mount).is_file()
results=[]
def retire_unit(unit):
 # The generated unit name is exclusive to this invocation. Never infer that
 # killing the systemd-run client stopped its service or namespace children.
 ctl=shutil.which('systemctl')
 group=None
 try:
  def inspect():
   r=subprocess.run([ctl,'--user','show','--property=LoadState','--property=ActiveState','--property=ControlGroup',unit],capture_output=True,text=True,timeout=5)
   values=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
   if values.get('LoadState') not in ['loaded','not-found']:
    raise RuntimeError('Cannot inspect owned unit')
   return values
  before=inspect()
  group=before.get('ControlGroup') or None
  if group and (not group.startswith('/') or not group.endswith('/'+unit)):
   raise RuntimeError('Unexpected owned unit cgroup')
  subprocess.run([ctl,'--user','stop','--no-block',unit],capture_output=True,text=True,timeout=5)
  deadline=time.monotonic()+12
  while True:
   current=inspect()
   events=Path('/sys/fs/cgroup'+group)/'cgroup.events' if group else None
   empty=events is None or not events.exists() or 'populated 0' in events.read_text().splitlines()
   if current.get('ActiveState') in ['inactive','failed'] and empty:
    return dict(unit=unit,retired=True)
   if time.monotonic()>=deadline: raise RuntimeError('Owned unit did not retire')
   time.sleep(0.1)
 except Exception as error:
  return dict(unit=unit,retired=False,error=str(error))
d=tempfile.mkdtemp(prefix='shiba-ssh-pid1-',dir='/dev/shm')
cleanup_safe=True
try:
 root=Path(d);root.chmod(0o700)
 source=root/'probe.rb';source.write_text(p['model']);source.chmod(0o600)
 bytecode=root/'probe.mrb'
 daemon=root/'daemon.py';daemon.write_text(p['daemon']);daemon.chmod(0o600)
 compiled=subprocess.run([p['files']['compiler']['path'],'-o',str(bytecode),str(source)],capture_output=True,text=True,timeout=20)
 results.append(dict(name='compile',exit=compiled.returncode,stdout=compiled.stdout,stderr=compiled.stderr))
 if not compiled.returncode:
  for mode in ['normal','early-exit','stubborn','wrong-executable','partial-publication','scoped-normal','scoped-early-exit']:
   unit=None
   run=root/mode;run.mkdir(mode=0o700)
   env=os.environ.copy();env.update(SHIBA_PROBE_PYTHON=python,SHIBA_PROBE_DAEMON=str(daemon),SHIBA_PROBE_LOADER=p['files']['loader']['path'],SHIBA_PROBE_CASE=mode)
   inner="import os,signal,subprocess;assert os.getpid()==1;signal.signal(signal.SIGCHLD,signal.SIG_DFL);subprocess.run(["+repr(mount)+",'--bind',"+repr(str(run))+",'/run'],check=True);os.execv("+repr(p['files']['loader']['path'])+","+repr([p['files']['loader']['path'],str(bytecode)])+")"
   command=[unshare,'--user','--map-root-user','--pid','--fork','--kill-child=KILL','--mount-proc',python,'-B','-c',inner]
   if mode.startswith('scoped-'):
    # Only this temporary user service delegates a cgroup subtree. Its namespace
    # PID1 stays in that subtree's root; the tested daemon alone joins the child.
    settings={k:v for k,v in env.items() if k.startswith('SHIBA_PROBE_')}
    # Make namespace setup explicit in a private script, avoiding nested shell
    # quoting. The bind source is resolved before hiding the host cgroup tree.
    entry=root/(mode+'-pid1.py')
    entry.write_text('import os,signal,subprocess\n'
      'assert os.getpid()==1\n'
      'signal.signal(signal.SIGCHLD,signal.SIG_DFL)\n'
      + 'subprocess.run('+repr([mount,'--bind',str(run),'/run'])+',check=True)\n'
      + 'subprocess.run(['+repr(mount)+",'--bind',os.environ['SHIBA_PROBE_CGROUP_ROOT'],'/sys/fs/cgroup'],check=True)\n"
      + 'os.execv('+repr(p['files']['loader']['path'])+','+repr([p['files']['loader']['path'],str(bytecode)])+')\n')
    entry.chmod(0o600)
    namespace_command=[unshare,'--user','--map-root-user','--cgroup','--pid','--fork','--kill-child=KILL','--mount-proc',python,'-B',str(entry)]
    worker='\n'.join([
      'import json,os,pathlib,subprocess',
      "entry=pathlib.Path('/proc/self/cgroup').read_text().strip()",
      "assert entry.startswith('0::/')",
      'env=os.environ.copy()',
      'env.update('+repr(settings)+')',
      "env['SHIBA_PROBE_CGROUP_ROOT']='/sys/fs/cgroup/'+entry[4:]",
      'r=subprocess.run('+repr(namespace_command)+',env=env,capture_output=True,text=True,timeout=20,start_new_session=True)',
      'print(json.dumps(dict(exit=r.returncode,stdout=r.stdout,stderr=r.stderr)))',
    ])
    unit='shiba-ssh-probe-'+uuid.uuid4().hex+'.service'
    command=[shutil.which('systemd-run'),'--user','--quiet','--pipe','--wait','--collect','--unit',unit,'-p','Delegate=yes','-p','RuntimeMaxSec=25s','-p','TimeoutStopSec=5s',python,'-B','-c',worker]
   try:
    r=subprocess.run(command,env=env,capture_output=True,text=True,timeout=40 if unit else 20,start_new_session=True)
    if mode.startswith('scoped-') and not r.returncode:
     item=json.loads(r.stdout);item['name']=mode;results.append(item)
    else:
     results.append(dict(name=mode,exit=r.returncode,stdout=r.stdout,stderr=r.stderr))
   except subprocess.TimeoutExpired as error:
    results.append(dict(name=mode,exit='timeout',stdout=str(error.stdout),stderr=str(error.stderr)))
   finally:
    if unit:
     retirement=retire_unit(unit)
     cleanup_safe=cleanup_safe and retirement['retired']
     if results and results[-1]['name']==mode: results[-1]['unit_retirement']=retirement
   if not cleanup_safe or results[-1]['exit'] != 0: break
finally:
 if cleanup_safe: shutil.rmtree(d)
accepted=cleanup_safe and len(results)==8 and all(x['exit']==0 for x in results) and all(x['stdout'].startswith('PASS ') for x in results[1:])
print(json.dumps(dict(accepted=accepted,architecture=platform.machine(),results=results,temporary_tree_retired=cleanup_safe,retained_fixture=None if cleanup_safe else d,scope='Actual ARM MRuby task/System helper/disabled watchdog clock as namespace PID1; modeled launch via private AF_UNIX Python daemon. Actual /proc/signals/specific-child waits and delegated cgroup2 retirement of setsid descendants. No actual Dropbear/switch-root/phone proof.')))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mobile_source', type=Path)
    parser.add_argument('receipt', type=Path)
    args = parser.parse_args()
    if args.receipt.exists():
        raise SystemExit('Receipt already exists; choose a fresh name')
    runtime = {
        'compiler': Path('/nix/store/384xslnpixc4bmizlhjd11xk9g14x3ia-mruby-2.1.2/bin/mrbc'),
        'loader': Path('/nix/store/k5rykb9gq90460zml6vj5dxib900v7ib-mobile-nixos-script-loader-0.2.0/bin/loader'),
    }
    files = {}
    for name, path in runtime.items():
        data = path.read_bytes()
        if data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', data, 18)[0] != 183:
            raise RuntimeError('Native AArch64 runtime required: ' + name)
        files[name] = dict(path=str(path), sha256=hashlib.sha256(data).hexdigest())
    parts = ['boot/lib/00-monkey_patches/file.rb', 'boot/init/lib/system.rb', 'boot/init/lib/shiba_watchdog.rb',
             'modules/stage-1/tasks/dropbear-sshd-task.rb']
    source = {name: (args.mobile_source / name).read_text() for name in parts}
    model = PRELUDE + '\n' + '\n'.join(source.values()) + '\n' + EPILOGUE
    payload = dict(files=files, model=model, daemon=DAEMON)
    remote = REMOTE.replace('PAYLOAD', repr(base64.b64encode(json.dumps(payload).encode()).decode()))
    command = ['rtk', 'proxy', 'ssh', '-T', '-p2222', '-o', 'BatchMode=yes', '-o',
               'ConnectTimeout=15', 'pyrocene',
               '/nix/store/3inr3nxzqarhb9rh1z7s2s20j8c0395h-python3-3.14.7/bin/python3 -B -']
    # Compile20 + five cases20 each + two scoped cases40/retirement30 each,
    # plus connection/response margin. Do not cut off remote cleanup early.
    result = subprocess.run(command, input=remote, capture_output=True, text=True, timeout=330)
    record = dict(exit=result.returncode, stdout=result.stdout, stderr=result.stderr,
                  runtime=files, script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  source={name: hashlib.sha256(text.encode()).hexdigest() for name, text in source.items()},
                  kernel_realizations=0, phone_mutations=0)
    with args.receipt.open('x') as output:
        json.dump(record, output, indent=2)
        output.write('\n')
    args.receipt.chmod(0o400)
    print(json.dumps(record, indent=2))
    if result.returncode or not json.loads(result.stdout)['accepted']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
