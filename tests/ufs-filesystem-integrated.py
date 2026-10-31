"""Actual full worker against private metadata/files and explicit kernel/tool adapters."""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
parser=argparse.ArgumentParser();parser.add_argument('--busybox',required=True);args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
sources='\n'.join((root/'tools'/('ufs-filesystem-'+name+'.sh')).read_text() for name in ('policy','transaction','device'))
cases=('success','stale-original','bad-ro','foreign-mapper','foreign-mount','unmount-failure','close-failure','corrupt','flush-failure')
for case in cases:
 with tempfile.TemporaryDirectory(prefix='shiba-fs-integrated-',dir='/dev/shm') as tmp:
  p=Path(tmp);run=p/'run';sys=p/'sys';proc=p/'proc';target=p/'target';part=sys/'devices/platform/controller/block/sda/sda13';disk=part.parent
  for d in (run/'watchdog',proc/'self',proc/'1/fd',sys/'class/block',sys/'class/watchdog/watchdog0',sys/'dev/block',sys/'block',part,disk/'queue',p/'dev/mapper',p/'model'):
   d.mkdir(parents=True,exist_ok=True)
  (proc/'self/status').write_text('Name: sh\nPPid: 1\n');(proc/'self/mountinfo').write_text('');(proc/'uptime').write_text('20.0 0\n')
  (proc/'1/fd/3').symlink_to('/dev/watchdog0');(run/'watchdog/status').write_text('owner_pid=1\nfeeding=1\n')
  for k,v in {'state':'active','timeout':'60','nowayout':'1'}.items():(sys/'class/watchdog/watchdog0'/k).write_text(v+'\n')
  for k,v in {'ro':'0','size':'499490816','dev':'8:0','queue/logical_block_size':'4096','queue/physical_block_size':'4096'}.items():(disk/k).write_text(v+'\n')
  for k,v in {'ro':'1' if case=='bad-ro' else '0','size':'131072','start':'1227824','partition':'13','dev':'8:13','uevent':'PARTNAME=boot_a'}.items():(part/k).write_text(v+'\n')
  (sys/'class/block/sda').symlink_to(disk);(sys/'class/block/sda13').symlink_to(part)
  with target.open('wb') as f:f.write(b'PUBLIC_INITIAL_BOOT_A_MODEL');f.truncate(67108864)
  original=hashlib.sha256(target.read_bytes()).hexdigest()
  if case=='stale-original':
   with target.open('r+b') as f:f.write(b'changed')
  code=sources.replace('1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478',original)
  for old,new in {'/sys/':str(sys)+'/', '/proc/':str(proc)+'/', '/run':str(run), '/dev/sda13':str(target), '/dev/mapper/':str(p/'dev/mapper')+'/'}.items():code=code.replace(old,new)
  home=run/'shiba-ufs-filesystem'
  harness='\nset -u\numask 077\nbb() {\n if [ "$1 $2" = \'id -u\' ]; then echo 0; return; fi\n if [ "$1" = uname ]; then echo 7.3.0-rc7-shiba-ufs-fs1; return; fi\n if [ "$1 ${2:-} ${3:-}" = \'stat -c %u:%a:%h:%s\' ]; then\n  value=$("$native_bb" "$@"); printf \'0:%s\\n\' "${value#*:}"; return\n fi\n "$native_bb" "$@"\n}\nemit() { printf \'%s\\n\' "$*" >>"$model/markers"; }\nSOURCE\nfscrypto_dev_number() {\n if [ "$1" = "$fc_target" ]; then echo 8:13\n elif [ "$1" = "$fc_mapper" ] && [ -L "$fc_mapper" ]; then echo 253:0\n else return 1; fi\n}\nmodel_mounts=0\nfc_exec() {\n printf \'%s\\n\' "$*" >>"$model/commands"\n case "$1" in\n  /bin/sh) [ "$2" = /libexec/ufs-filesystem-preflight.sh ] ;;\n  /bin/cryptsetup)\n   case "$2" in\n    luksFormat)\n     [ "$fc_format_attempted" = 1 ] || exit 91\n     for arg in "$@"; do last=$arg; done; [ "$last" = "$fc_target" ] || exit 92\n     printf \'MODELED_LUKS_HEADER\' | "$native_bb" dd "of=$fc_target" conv=notrunc\n     : >"$model/formatted" ;;\n    open)\n     case " $* " in *" $fc_home/wrong "*) printf \'No key available with this passphrase.\\n\' >&2; return 2 ;; esac\n     [ -f "$model/formatted" ] || exit 93\n     mapped=$sys/devices/virtual/block/dm-0\n     "$native_bb" mkdir -p "$mapped/dm" "$mapped/slaves"\n     printf \'0\\n\' >"$mapped/ro"; printf \'253:0\\n\' >"$mapped/dev"; printf \'98304\\n\' >"$mapped/size"\n     printf \'%s\\n\' "$fc_name" >"$mapped/dm/name"; printf \'CRYPT-LUKS2-public-%s\\n\' "$fc_name" >"$mapped/dm/uuid"\n     slave=$part; [ "$scenario" != foreign-mapper ] || slave=$model/foreign\n     "$native_bb" ln -s "$slave" "$mapped/slaves/sda13"\n     "$native_bb" ln -s "$mapped" "$sys/dev/block/253:0"\n     "$native_bb" ln -s "$mapped" "$sys/block/dm-0"\n     "$native_bb" ln -s "$model/node" "$fc_mapper"; : >"$model/node" ;;\n    close)\n     [ "$scenario" != close-failure ] || return 37\n     "$native_bb" rm "$fc_mapper" "$sys/dev/block/253:0" "$sys/block/dm-0" "$model/node"\n     "$native_bb" rm -r "$sys/devices/virtual/block/dm-0" ;;\n    *) exit 94 ;;\n   esac ;;\n  /bin/dmsetup) printf \'0 98304 crypt\\n\' ;;\n  /bin/mke2fs)\n   case " $* " in *" -E nodiscard,lazy_itable_init=0,lazy_journal_init=0 "*) ;; *) exit 95 ;; esac\n   : >"$model/ext4" ;;\n  /bin/e2fsck) [ -f "$model/ext4" ] ;;\n  /bin/shiba-ufs-fs-flush)\n   [ ! -e "$fc_mapper" ] && [ ! -L "$fc_mapper" ] && [ "$scenario" != flush-failure ] || return 37\n   printf \'{"kind":"flush","accepted":true}\\n\' ;;\n  /bin/busybox)\n   shift\n   case "$1" in\n    mount)\n     if [ "$3" = tmpfs ]; then\n      printf \'66 60 0:111 / %s rw - tmpfs tmpfs rw\\n\' "$fc_work" >>"$proc/self/mountinfo"\n     else\n      [ -L "$fc_mapper" ] && [ -f "$model/ext4" ] || exit 96\n      [ ! -f "$model/proof.dat" ] || "$native_bb" cp "$model/proof.dat" "$fc_mount/proof.dat"\n      model_mounts=$((model_mounts+1))\n      if [ "$scenario:$model_mounts" = corrupt:2 ]; then printf corrupt >"$fc_mount/proof.dat"; fi\n      devt=253:0; [ "$scenario" != foreign-mount ] || devt=8:0\n      printf \'77 60 %s / %s rw - ext4 %s rw\\n\' "$devt" "$fc_mount" "$fc_mapper" >>"$proc/self/mountinfo"\n     fi ;;\n    umount)\n     [ "$scenario" != unmount-failure ] || return 37\n     [ ! -f "$fc_mount/proof.dat" ] || "$native_bb" mv "$fc_mount/proof.dat" "$model/proof.dat"\n     "$native_bb" awk -v path="$fc_mount" \'$5!=path\' "$proc/self/mountinfo" >"$model/mountinfo"\n     "$native_bb" mv "$model/mountinfo" "$proc/self/mountinfo" ;;\n    dd)\n     input=;output=;direct=0\n     for arg in "$@"; do case "$arg" in if=*)input=${arg#if=};;of=*)output=${arg#of=};;iflag=direct)direct=1;;esac;done\n     [ "$input" = "$fc_target" ] && [ "$direct" = 1 ] || exit 97\n     "$native_bb" dd "if=$input" "of=$output" bs=4096 count=16384 ;;\n    sync) [ "$2" = -f ] ;;\n    cp|cmp|grep) "$native_bb" "$@" ;;\n    *) exit 98 ;;\n   esac ;;\n  *) exit 99 ;;\n esac\n}\nif fscrypto_main; then status=0; else status=$?; fi\nprintf \'%d\\n\' "$status"\n'
  # Reject fixture leaks into the build host's metadata trees.
  guard=' for arg in "$@"; do case "$arg" in /run|/run/*|/proc|/proc/*|/sys|/sys/*) printf \'unadapted host metadata: %s\\n\' "$arg" >&2; return 99 ;; esac; done\n'
  harness=harness.replace('bb() {\n','bb() {\n'+guard,1)
  code=harness.replace('SOURCE',code)
  prefix='native_bb='+shlex.quote(args.busybox)+'; scenario='+shlex.quote(case)+'; sys='+shlex.quote(str(sys))+'; proc='+shlex.quote(str(proc))+'; part='+shlex.quote(str(part))+'; model='+shlex.quote(str(p/'model'))+';\n'
  r=subprocess.run([args.busybox,'sh','-c',prefix+code],capture_output=True,text=True,timeout=15)
  assert r.returncode==0,(case,r.returncode,r.stdout,r.stderr)
  assert (home/'result.json').exists(),(case,r.stdout,r.stderr,(p/'model/markers').read_text() if (p/'model/markers').exists() else '')
  result=json.loads((home/'result.json').read_text())
  expected=case=='success'
  assert result['accepted']==expected and r.stdout.strip()==('0' if expected else '1'),(case,result,r.stdout,r.stderr)
  if case in ('stale-original','bad-ro'):assert not result['format_attempted'] and not (p/'model/formatted').exists(),(case,result)
  else:assert result['format_attempted'] and result['restoration_required'],(case,result)
  if expected:
   assert not (home/'mnt/proof.dat').exists() and not (sys/'block/dm-0').exists()
   assert result['ciphertext_sha256']==hashlib.sha256(target.read_bytes()).hexdigest()!=original
   assert (home/'ciphertext.sha256').read_text()==result['ciphertext_sha256']+'\n'
print(json.dumps({'cases':len(cases),'actual_whole_worker':True,'scope':'real private files/metadata/payload/hash; devices,crypto,mount,flush and direct I/O modeled'}))
