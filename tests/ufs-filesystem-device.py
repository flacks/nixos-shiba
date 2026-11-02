"""Run actual mapper/cleanup adapters with private metadata and modeled commands."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
parser=argparse.ArgumentParser();parser.add_argument('--busybox',required=True);args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
source=(root/'tools/ufs-filesystem-device.sh').read_text()
policy=(root/'tools/ufs-filesystem-policy.sh').read_text()
for case in ('map','wrong-status','foreign-slave','cleanup','foreign-mount','foreign-map','umount-failed','close-failed',
             'failed-dev-read','failed-slave-read'):
 with tempfile.TemporaryDirectory(prefix='shiba-fs-device-',dir='/dev/shm') as tmp:
  p=Path(tmp);sys=p/'sys';mapped=sys/'devices/virtual/block/dm-0';part=p/'physical/sda/sda13'
  for d in (mapped/'dm',mapped/'slaves',sys/'dev/block',sys/'class/block',part):d.mkdir(parents=True,exist_ok=True)
  for key,value in {'ro':'0','dev':'253:0','size':'98304','dm/name':'shiba-ufs-filesystem-v1','dm/uuid':'CRYPT-LUKS2-public-shiba-ufs-filesystem-v1'}.items():(mapped/key).write_text(value+'\n')
  (mapped/'slaves/sda13').symlink_to(part)
  if case=='foreign-slave':(mapped/'slaves/sda13').unlink();(mapped/'slaves/sda13').symlink_to(p/'elsewhere')
  (sys/'dev/block/253:0').symlink_to(mapped);(sys/'class/block/sda13').symlink_to(part)
  code='bb() { '+shlex.quote(args.busybox)+' "$@"; };\n'+policy+'\n'+source.replace('/sys/',str(sys)+'/')
  code+='\nfc_mapper=/dev/mapper/shiba-ufs-filesystem-v1\nfc_name=shiba-ufs-filesystem-v1\nfc_mount=/run/shiba-ufs-filesystem/mnt\nfscrypto_target_ok() { return 0; }\nfscrypto_dev_number() { [ "$1" = "$fc_mapper" ] && echo 253:0; }\nfc_exec() {\n    [ "$1 $2 $3" = \'/bin/dmsetup status shiba-ufs-filesystem-v1\' ] || exit 91\n    [ "$scenario" != wrong-status ] && echo \'0 98304 crypt\' || echo \'1 98304 crypt\'\n}\nif [ "$scenario" = map ] || [ "$scenario" = wrong-status ] || [ "$scenario" = foreign-slave ]; then\n    fscrypto_map_ok\nelse\n    mounted=1; mapped=1; calls=\n    fscrypto_mount_absent() { [ "$mounted" = 0 ]; }\n    fscrypto_map_absent() { [ "$mapped" = 0 ]; }\n    fscrypto_mount_ok() { [ "$scenario" != foreign-mount ]; }\n    fscrypto_map_ok() { [ "$scenario" != foreign-map ]; }\n    fc_exec() {\n        case "$1 $2" in\n            \'/bin/busybox umount\') calls="${calls}U"; [ "$scenario" != umount-failed ] || return 37; mounted=0 ;;\n            \'/bin/cryptsetup close\') calls="${calls}C"; [ "$scenario" != close-failed ] || return 37; mapped=0 ;;\n            *) exit 92 ;;\n        esac\n    }\n    if fscrypto_cleanup; then status=0; else status=$?; fi\n    printf \'%s:%s:%s:%s\\n\' "$status" "$calls" "$mounted" "$mapped"\nfi\n'
  code='scenario='+shlex.quote(case)+';\n'+code
  if case in ('failed-dev-read','failed-slave-read'):
   code=code.replace('[ "$scenario" = map ] ||', '[ "$scenario" = "'+case+'" ] || [ "$scenario" = map ] ||')
   command='cat' if case=='failed-dev-read' else 'readlink'
   path=str(mapped/'dev') if case=='failed-dev-read' else str(sys/'class/block/sda13')
   code=code.replace('"$@"; };', '"$@"; rc=$?; if [ "$1" = '+shlex.quote(command)+' ]; then for arg in "$@"; do [ "$arg" != '+shlex.quote(path)+' ] || return 37; done; fi; return "$rc"; };',1)
  r=subprocess.run([args.busybox,'sh','-c',code],capture_output=True,text=True,timeout=5)
  if case in ('map','wrong-status','foreign-slave','failed-dev-read','failed-slave-read'):
   assert (r.returncode==0)==(case=='map'),(case,r.returncode,r.stdout,r.stderr)
  else:
   assert r.returncode==0,(case,r.stderr)
   status,calls,mounted,exists=r.stdout.strip().split(':')
   expected={'cleanup':('0','UC','0','0'),'foreign-mount':('1','','1','1'),'foreign-map':('1','U','0','1'),'umount-failed':('1','U','1','1'),'close-failed':('1','UC','0','1')}[case]
   assert (status,calls,mounted,exists)==expected,(case,r.stdout,r.stderr)
print(json.dumps({'cases':10,'actual_shell_adapters':True,'scope':'modeled devt/DM status/commands; real private metadata; no block device'}))
