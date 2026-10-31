"""Actual direct-read/hash shell flow with the block read adapted to a RAM file."""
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
for case in ('before','after','short','read-failure','bad-hash','preflight-failure','existing'):
 with tempfile.TemporaryDirectory(prefix='shiba-fs-hash-',dir='/dev/shm') as tmp:
  p=Path(tmp);work=p/'work';work.mkdir();target=p/'target'
  with target.open('wb') as f:f.write(b'PUBLIC_UFS_FIXTURE');f.truncate(67108864)
  digest=hashlib.sha256(target.read_bytes()).hexdigest()
  phase='after' if case=='after' else 'before'
  if case=='existing':(work/'before.full').write_bytes(b'preserve')
  code='native_bb='+shlex.quote(args.busybox)+'; fc_target='+shlex.quote(str(target))+'; fc_work='+shlex.quote(str(work))+'; scenario='+shlex.quote(case)+'; phase='+shlex.quote(phase)+';\n'
  code+='umask 077\nbb() {\n    if [ "$1" = sha256sum ] && [ "$scenario" = bad-hash ]; then echo invalid; return; fi\n    "$native_bb" "$@"\n}\nSOURCE\nPOLICY\nfscrypto_target_ok() { return 0; }\nfscrypto_map_absent() { return 0; }\nfscrypto_mount_absent() { return 0; }\nfscrypto_work_mount_ok() { return 0; }\nfc_exec() {\n    case "$1 $2" in\n        \'/bin/sh /libexec/ufs-filesystem-preflight.sh\') [ "$scenario" != preflight-failure ] ;;\n        \'/bin/busybox dd\')\n            [ "$scenario" != read-failure ] || return 37\n            shift 2; direct=0; output=; input=; bs=; count=\n            for arg in "$@"; do case "$arg" in\n                iflag=direct) direct=1 ;;\n                if=*) input=${arg#if=} ;;\n                of=*) output=${arg#of=} ;;\n                bs=*) bs=${arg#bs=} ;;\n                count=*) count=${arg#count=} ;;\n                *) exit 91 ;; esac; done\n            [ "$direct:$bs:$count" = 1:4096:16384 ] && [ "$input" = "$fc_target" ] && [ "$output" = "$fc_work/$phase.full" ] || exit 92\n            [ "$scenario" != short ] || count=1\n            "$native_bb" dd "if=$input" "of=$output" "bs=$bs" "count=$count" ;;\n        *) exit 93 ;;\n    esac\n}\nfc_last_sha=stale\nif fscrypto_full_hash "$phase"; then status=0; else status=$?; fi\nprintf \'%s:%s\\n\' "$status" "$fc_last_sha"\n'
  code=code.replace('SOURCE',source).replace('POLICY',policy)
  r=subprocess.run([args.busybox,'sh','-c',code],capture_output=True,text=True,timeout=10)
  assert r.returncode==0,(case,r.stdout,r.stderr)
  status,actual=r.stdout.strip().split(':')
  if case in ('before','after'):assert status=='0' and actual==digest,(case,r.stdout,r.stderr)
  else:
   assert status!='0' and actual=='',(case,r.stdout,r.stderr)
   if case=='existing':assert (work/'before.full').read_bytes()==b'preserve'
print(json.dumps({'cases':7,'actual_shell_hash_flow':True,'scope':'real private64MiB read/hash; direct flag checked but block/O_DIRECT adapted; no device'}))
