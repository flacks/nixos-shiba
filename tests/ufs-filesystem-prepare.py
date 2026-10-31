"""Run actual preparation with RAM files and explicit mount/block-read adapters."""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
parser=argparse.ArgumentParser();parser.add_argument('--busybox',required=True);args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
source=(root/'tools/ufs-filesystem-device.sh').read_text();policy=(root/'tools/ufs-filesystem-policy.sh').read_text()
for case in ('success','stale-original','short-original','mount-failure'):
 with tempfile.TemporaryDirectory(prefix='shiba-fs-prepare-',dir='/dev/shm') as tmp:
  p=Path(tmp);home=p/'home';home.mkdir();target=p/'target'
  with target.open('wb') as f:f.write(b'PUBLIC_PREPARE_FIXTURE');f.truncate(67108864)
  digest=hashlib.sha256(target.read_bytes()).hexdigest()
  if case=='stale-original':
   with target.open('r+b') as f:f.write(b'changed')
  if case=='short-original':target.write_bytes(b'short')
  code='native_bb='+shlex.quote(args.busybox)+'; fc_home='+shlex.quote(str(home))+'; fc_work='+shlex.quote(str(home/'work'))+'; fc_mount='+shlex.quote(str(home/'mnt'))+'; fc_target='+shlex.quote(str(target))+'; scenario='+shlex.quote(case)+';\n'
  code+='umask 077\nbb() { "$native_bb" "$@"; }\nSOURCE\nPOLICY\nmounted=0\nfscrypto_target_ok() { return 0; }\nfscrypto_map_absent() { return 0; }\nfscrypto_mount_absent() { return 0; }\nfscrypto_work_mount_ok() { [ "$mounted" = 1 ]; }\nfc_exec() {\n case "$1 $2" in\n  \'/bin/sh /libexec/ufs-filesystem-preflight.sh\') return 0 ;;\n  \'/bin/busybox mount\')\n    [ "$scenario" != mount-failure ] || return 37\n    [ "$*" = "/bin/busybox mount -t tmpfs -o size=128m,mode=0700,nodev,nosuid,noexec tmpfs $fc_work" ] || exit 91\n    mounted=1 ;;\n  \'/bin/busybox dd\')\n    shift 2; [ "$*" = "if=$fc_target of=$fc_work/before.full bs=4096 count=16384 iflag=direct" ] || exit 92\n    "$native_bb" dd "if=$fc_target" "of=$fc_work/before.full" bs=4096 count=16384 ;;\n  *) exit 93 ;;\n esac\n}\nfc_before_verified=0\nif fscrypto_prepare; then status=0; else status=$?; fi\nprintf \'%s:%s\\n\' "$status" "$fc_before_verified"\n'
  code=code.replace('SOURCE',source).replace('POLICY',policy).replace('1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478',digest)
  r=subprocess.run([args.busybox,'sh','-c',code],capture_output=True,text=True,timeout=10)
  assert r.returncode==0,(case,r.stdout,r.stderr)
  status,verified=r.stdout.strip().split(':')
  if case=='success':
   assert (status,verified)==('0','1') and not (home/'work/before.full').exists()
   assert (home/'key').read_text()=='shiba-public-disposable-fixture-v1\n'
   assert (home/'wrong').read_text()=='shiba-public-wrong-fixture-v1\n'
   assert (home/'payload').read_bytes()==b'SHIBA_RAM_CRYPTO_PUBLIC_FIXTURE_v1\n'*4096
  else:assert status!='0' and verified=='0',(case,r.stdout,r.stderr)
print(json.dumps({'cases':4,'actual_shell_preparation':True,'scope':'real private fixture/read/hash; mount and direct block read adapted; no device'}))
