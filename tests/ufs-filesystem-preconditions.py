"""Actual early worker gates with private proc/watchdog metadata; no hardware."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
parser=argparse.ArgumentParser();parser.add_argument('--busybox',required=True);args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
source=(root/'tools/ufs-filesystem-device.sh').read_text();policy=(root/'tools/ufs-filesystem-policy.sh').read_text()
cases=('success','nonroot','wrong-kernel','wrong-parent','duplicate-parent','wrong-owner','not-feeding','wrong-fd','wrong-nowayout','old-home','occupied-mapper',
       'failed-id','failed-uname','failed-readlink','failed-cat','failed-stat')
for case in cases:
 with tempfile.TemporaryDirectory(prefix='shiba-fs-preconditions-',dir='/dev/shm') as tmp:
  p=Path(tmp)
  for d in ('proc/self','proc/1/fd','run/watchdog','sys/class/watchdog/watchdog0','dev/mapper'):(p/d).mkdir(parents=True,exist_ok=True)
  (p/'proc/self/status').write_text('Name: sh\nPPid: 1\n')
  (p/'proc/1/fd/3').symlink_to('/dev/watchdog0')
  (p/'run/watchdog/status').write_text('owner_pid=1\nfeeding=1\n')
  for key,value in {'state':'active','timeout':'60','nowayout':'1'}.items():(p/'sys/class/watchdog/watchdog0'/key).write_text(value+'\n')
  if case=='wrong-parent':(p/'proc/self/status').write_text('PPid: 2\n')
  elif case=='duplicate-parent':(p/'proc/self/status').write_text('PPid: 1\nPPid: 1\n')
  elif case=='wrong-owner':(p/'run/watchdog/status').write_text('owner_pid=2\nfeeding=1\n')
  elif case=='not-feeding':(p/'run/watchdog/status').write_text('owner_pid=1\nfeeding=0\n')
  elif case=='wrong-fd':(p/'proc/1/fd/3').unlink();(p/'proc/1/fd/3').symlink_to('/dev/watchdog1')
  elif case=='wrong-nowayout':(p/'sys/class/watchdog/watchdog0/nowayout').write_text('0\n')
  elif case=='old-home':(p/'run/shiba-ufs-filesystem').mkdir()
  elif case=='occupied-mapper':(p/'dev/mapper/shiba-ufs-filesystem-v1').touch()
  code=policy+'\n'+source
  for old,new in {'/proc/':str(p/'proc')+'/', '/sys/':str(p/'sys')+'/', '/run':str(p/'run')}.items():code=code.replace(old,new)
  code='native_bb='+shlex.quote(args.busybox)+'; scenario='+shlex.quote(case)+';\n'+code
  # A fixture must not borrow the build host's proc/sys/run metadata.
  code+='\nbb() {\n for arg in "$@"; do case "$arg" in /run|/run/*|/proc|/proc/*|/sys|/sys/*) printf \'unadapted host metadata: %s\\n\' "$arg" >&2; return 99 ;; esac; done\n if [ "$1 $2" = \'id -u\' ]; then [ "$scenario" = nonroot ] && echo 1000 || echo 0; return; fi\n if [ "$1" = uname ]; then [ "$scenario" = wrong-kernel ] && echo other || echo 7.3.0-rc7-shiba-ufs-fs1; return; fi\n "$native_bb" "$@"\n}\nfc_home=HOME_PATH\nfc_mapper=MAPPER_PATH\nfc_name=shiba-ufs-filesystem-v1\nfscrypto_preflight\n'
  code=code.replace('HOME_PATH',shlex.quote(str(p/'run/shiba-ufs-filesystem'))).replace('MAPPER_PATH',shlex.quote(str(p/'dev/mapper/shiba-ufs-filesystem-v1')))
  # Let each metadata producer print its genuine successful output before
  # returning failure; predicates must check status as well as content.
  code=code.replace('echo 0; return;', 'echo 0; [ "$scenario" != failed-id ]; return;')
  code=code.replace('echo 7.3.0-rc7-shiba-ufs-fs1; return;', 'echo 7.3.0-rc7-shiba-ufs-fs1; [ "$scenario" != failed-uname ]; return;')
  code=code.replace('"$native_bb" "$@"\n}', '"$native_bb" "$@"; rc=$?\n [ "$scenario" != "failed-$1" ] || return 37\n return "$rc"\n}')
  r=subprocess.run([args.busybox,'sh','-c',code],capture_output=True,text=True,timeout=5)
  assert (r.returncode==0)==(case=='success'),(case,r.returncode,r.stdout,r.stderr)
print(json.dumps({'cases':len(cases),'actual_early_worker_gates':True,'scope':'private proc/watchdog/sysfs metadata and modeled UID/kernel; no device'}))
