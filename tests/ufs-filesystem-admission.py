"""Check format admission against actual shell logic; no device or command executes."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
parser=argparse.ArgumentParser();parser.add_argument('--busybox',required=True);args=parser.parse_args()
source=(Path(__file__).resolve().parents[1]/'tools/ufs-filesystem-device.sh').read_text()
cases={'valid':('599.0',True),'late':('600.0',False),'crossing':('601.0',False),
       'malformed':('bad',False),'negative':('-1.0',False),'leadingzero':('0599.0',False),
       'unverified':('599.0',False),'metadata-failure':('599.0',False)}
for case,(age,expected) in cases.items():
 with tempfile.TemporaryDirectory(prefix='shiba-fs-admission-',dir='/dev/shm') as tmp:
  p=Path(tmp);(p/'uptime').write_text('599.0 0\n')
  code=source.replace('/proc/uptime',str(p/'uptime'))
  code+='\nfc_before_verified=1\nfscrypto_target_ok() { return 0; }\nfscrypto_map_absent() { return 0; }\nfscrypto_mount_absent() { return 0; }\nfscrypto_work_mount_ok() { return 0; }\nfc_exec() {\n    [ "$1 $2" = \'/bin/sh /libexec/ufs-filesystem-preflight.sh\' ] || exit 91\n    printf \'%s 0\\n\' "$age" >UPTIME\n    [ "$scenario" != metadata-failure ]\n}\n[ "$scenario" != unverified ] || fc_before_verified=0\nfscrypto_can_format\n'
  code='age='+shlex.quote(age)+'; scenario='+shlex.quote(case)+';\n'+code.replace('UPTIME',shlex.quote(str(p/'uptime')))
  r=subprocess.run([args.busybox,'sh','-c',code],capture_output=True,text=True,timeout=5)
  assert (r.returncode==0)==expected,(case,r.returncode,r.stdout,r.stderr)
print(json.dumps({'cases':len(cases),'actual_shell_admission':True,'scope':'modeled metadata completion; real private uptime file; no physical I/O'}))
