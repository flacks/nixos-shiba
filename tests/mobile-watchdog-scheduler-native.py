"""Run the real scheduler, service and task class with the stripped ARM loader.

The singleton adoption list is empty so no device or sysfs operation can run.
The service's real tick sees no adopted descriptor. This tests the startup
namespace boundary, not adoption, watchdog feeding, task graph or switch-root.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import json
import struct
import subprocess


PRELUDE = r'''
class SchedulerFixtureLogger
  def method_missing(*_args); end
end
$logger = SchedulerFixtureLogger.new
module Configuration
  def self.[](key)
    return {"enabled" => true} if key == "shibaWatchdog"
    return 1 if key == "stage"
    nil
  end
end
module Progress
  def self.update(_value); end
end
module Hal
  module Recovery
    def self.wants_recovery?; false; end
  end
end
'''

PROBE = r'''
raise "Wrong namespace fixture" unless ::ShibaWatchdog.respond_to?(:tick) && !Tasks::ShibaWatchdog.respond_to?(:tick)
{
  "file_realpath" => File.respond_to?(:realpath),
  "file_stat" => File.respond_to?(:stat),
  "file_close_on_exec_setter" => File.instance_methods.include?(:close_on_exec=),
  "file_syswrite" => File.instance_methods.include?(:syswrite),
  "process_pid" => Process.respond_to?(:pid),
  "process_clock_gettime" => Process.respond_to?(:clock_gettime),
  "process_wait" => Process.respond_to?(:wait),
  "process_kill" => Process.respond_to?(:kill),
  "kernel_spawn" => Kernel.respond_to?(:spawn)
}.each { |key, value| puts "SHIBA_RUNTIME_CAPABILITY #{key}=#{value ? 1 : 0}" }
class SchedulerNamespaceFixture < Task
  def run; $scheduler_namespace_ran = true; end
end
Tasks.instance_variable_set(:@singletons_to_be_instantiated, [])
Tasks.instance_variable_set(:@tasks, [])
task = SchedulerNamespaceFixture.new
Tasks.go
raise "Scheduler did not run fixture" unless task.ran && $scheduler_namespace_ran
puts "SHIBA_WATCHDOG_SCHEDULER_OK"
'''

REMOTE = r'''
from pathlib import Path
import base64,hashlib,json,os,platform,shutil,subprocess,tempfile
p=json.loads(base64.b64decode(__PAYLOAD__))
if platform.machine()!='aarch64':raise RuntimeError('Native ARM required')
for item in [p['loader'],p['compiler']]:
 if hashlib.sha256(Path(item['path']).read_bytes()).hexdigest()!=item['sha256']:raise RuntimeError('Selected runtime/compiler changed')
root=Path(tempfile.mkdtemp(prefix='shiba-watchdog-namespace-',dir='/dev/shm'));root.chmod(0o700)
try:
 source=root/'scheduler.rb';source.write_text(p['program'])
 bytecode=root/'scheduler.mrb'
 compilation=subprocess.run([p['compiler']['path'],'-o',str(bytecode),str(source)],capture_output=True,text=True,timeout=10)
 if compilation.returncode:raise RuntimeError('Fixture compilation failed: '+compilation.stderr)
 env=os.environ.copy();env['LD_LIBRARY_PATH']=p['lib']
 result=subprocess.run([p['loader']['path'],str(bytecode)],env=env,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=10)
 accepted=result.returncode==0 and 'SHIBA_WATCHDOG_SCHEDULER_OK' in result.stdout
 capabilities={}
 for row in result.stdout.splitlines():
  if row.startswith('SHIBA_RUNTIME_CAPABILITY '):
   name,value=row[len('SHIBA_RUNTIME_CAPABILITY '):].split('=');capabilities[name]=value=='1'
 print(json.dumps(dict(accepted=accepted,architecture=platform.machine(),exit=result.returncode,
  stdout=result.stdout,stderr=result.stderr,capabilities=capabilities,
  source_files=p['source_files'],program_sha256=hashlib.sha256(p['program'].encode()).hexdigest(),
  loader=p['loader'],compiler=p['compiler'],phone_operations=0,kernel_realizations=0,
  limits='Real scheduler/service/task namespace before adoption; no device/sysfs access, feeding or switch-root proof.'),indent=2))
finally:shutil.rmtree(root)
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mobile-source', type=Path, required=True)
    parser.add_argument('--extra-utils', type=Path, required=True)
    parser.add_argument('--compiler', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    if args.receipt.exists():
        raise ValueError('Prior receipt exists; use a fresh attempt')
    names = ['boot/init/lib/shiba_watchdog.rb', 'boot/init/lib/task.rb',
             'boot/init/tasks/shiba_watchdog.rb']
    sources = {name: (args.mobile_source / name).read_text() for name in names}
    source_files = {name: hashlib.sha256(data.encode()).hexdigest() for name, data in sources.items()}
    runtime = {}
    for name, path in [('loader', args.extra_utils / 'bin/loader'), ('compiler', args.compiler)]:
        data = path.read_bytes()
        if data[:4] != b'\x7fELF' or struct.unpack_from('<H', data, 18)[0] != 183:
            raise ValueError('Select the actual ARM runtime and compiler')
        runtime[name] = dict(path=str(path), sha256=hashlib.sha256(data).hexdigest())
    payload = dict(**runtime, lib=str(args.extra_utils / 'lib'), source_files=source_files,
                   program=PRELUDE + '\n' + '\n'.join(sources.values()) + '\n' + PROBE)
    remote = REMOTE.replace('__PAYLOAD__', repr(base64.b64encode(json.dumps(payload).encode()).decode()))
    result = subprocess.run(['ssh', '-T', '-p2222', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
                             'pyrocene', '/nix/store/3inr3nxzqarhb9rh1z7s2s20j8c0395h-python3-3.14.7/bin/python3 -I -'],
                            input=remote, capture_output=True, text=True, timeout=60)
    record = dict(exit=result.returncode, stdout=result.stdout, stderr=result.stderr,
                  source=str(args.mobile_source), source_files=source_files, runtime=runtime,
                  test_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    with args.receipt.open('x') as output:
        json.dump(record, output, indent=2); output.write('\n')
    args.receipt.chmod(0o400)
    print(json.dumps(record, indent=2))
    if result.returncode or not json.loads(result.stdout)['accepted']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
