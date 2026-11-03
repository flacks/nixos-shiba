"""Exercise the real stripped ARM loader with closed standard descriptors.

Only /dev/null and /dev/kmsg paths in the production fragment are adapted to
private regular fixture files. No init tasks, mounts, devices or kernel builds.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import json
import struct
import subprocess


REMOTE = r'''
from pathlib import Path
import base64,hashlib,json,os,platform,shlex,shutil,subprocess,tempfile
p=json.loads(base64.b64decode(__PAYLOAD__))
if platform.machine()!='aarch64':raise RuntimeError('Native ARM execution required')
for item in p['runtime'].values():
 if hashlib.sha256(Path(item['path']).read_bytes()).hexdigest()!=item['sha256']:raise RuntimeError('Selected runtime changed')
root=Path(tempfile.mkdtemp(prefix='shiba-stdio-regression-',dir='/dev/shm'));root.chmod(0o700)
source=root/'marker.rb';source.write_text('raise "Wrong stdio descriptors" unless STDIN.fileno==0 && STDOUT.fileno==1 && STDERR.fileno==2; puts "STDOUT_REACHED"; STDERR.puts "STDERR_REACHED"; f=File.open(ARGV[0],"w");f.write("reached\\n");f.close;exit 0\n')
bytecode=root/'marker.mrb'
subprocess.run([p['compiler'],'-o',str(bytecode),str(source)],check=True,capture_output=True,timeout=10)
env=os.environ.copy();env['LD_LIBRARY_PATH']=p['lib'];results=[]
def closed():
 for fd in [0,1,2]:
  try:os.close(fd)
  except OSError:pass
try:
 for missing,bootstrap in [(False,False),(True,False),(True,True),(False,True)]:
  name=('closed' if missing else 'valid')+('-bootstrap' if bootstrap else '-control')
  marker=root/(name+'.marker');log=root/(name+'.log');null=root/(name+'.null');null.write_bytes(b'')
  if bootstrap:
   fragment=p['fragment'].replace('/dev/null',str(null)).replace('/dev/kmsg',str(log))
   command=[p['runtime']['shell']['path'],'-c',fragment+'\nexec '+shlex.join([p['runtime']['loader']['path'],str(bytecode),str(marker)])]
  else:command=[p['runtime']['loader']['path'],str(bytecode),str(marker)]
  result=subprocess.run(command,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,preexec_fn=closed if missing else None,timeout=5)
  expected=1 if missing and not bootstrap else 0
  record=dict(name=name,exit=result.returncode,expected_exit=expected,marker_reached=marker.exists(),stdout=result.stdout.decode(errors='replace'),stderr=result.stderr.decode(errors='replace'),private_log=log.read_text() if log.exists() else '')
  results.append(record)
  if result.returncode!=expected or marker.exists()!=(expected==0):raise RuntimeError('Unexpected native stdio result: '+name)
  if bootstrap and not all(text in record['private_log'] for text in ['STDOUT_REACHED','STDERR_REACHED']):raise RuntimeError('Bootstrap did not redirect both output streams')
 print(json.dumps(dict(accepted=True,architecture=platform.machine(),results=results,source_fragment_sha256=p['fragment_sha256'],kernel_realizations=0,phone_operations=0,limits='Private regular files model /dev/null and /dev/kmsg. Actual devtmpfs/device availability, printk rate policy, complete init wrapper/tasks and phone boot remain separate qualifications.'),indent=2))
finally:shutil.rmtree(root)
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extra-utils', type=Path, required=True)
    parser.add_argument('--compiler', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    if args.receipt.exists():
        raise ValueError('Preserve the prior receipt; select a new attempt name')
    fragment = (Path(__file__).resolve().parents[1] / 'profiles/shiba-init-stdio.sh').read_text()
    runtime = {}
    for name, binary in [('shell', 'busybox'), ('loader', 'loader')]:
        path = args.extra_utils / 'bin' / binary
        data = path.read_bytes()
        if data[:4] != b'\x7fELF' or struct.unpack_from('<H', data, 18)[0] != 183:
            raise ValueError('Select the actual ARM initrd utility')
        runtime[name] = dict(path=str(path), sha256=hashlib.sha256(data).hexdigest())
    # BusyBox dispatches sh using argv[0], so select its actual sh symlink.
    runtime['shell']['path'] = str(args.extra_utils / 'bin/sh')
    payload = dict(runtime=runtime, compiler=str(args.compiler), lib=str(args.extra_utils / 'lib'),
                   fragment=fragment, fragment_sha256=hashlib.sha256(fragment.encode()).hexdigest())
    remote = REMOTE.replace('__PAYLOAD__', repr(base64.b64encode(json.dumps(payload).encode()).decode()))
    result = subprocess.run(['ssh', '-T', '-p2222', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
                             'pyrocene', '/nix/store/3inr3nxzqarhb9rh1z7s2s20j8c0395h-python3-3.14.7/bin/python3 -B -'],
                            input=remote, capture_output=True, text=True, timeout=60)
    record = dict(exit=result.returncode, stdout=result.stdout, stderr=result.stderr,
                  runtime=runtime, fragment_sha256=payload['fragment_sha256'],
                  test_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    with args.receipt.open('x') as output:
        json.dump(record, output, indent=2)
        output.write('\n')
    args.receipt.chmod(0o400)
    print(json.dumps(record, indent=2))
    if result.returncode or not json.loads(result.stdout)['accepted']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
