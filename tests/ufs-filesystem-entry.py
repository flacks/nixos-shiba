"""Run the actual entry point's refusal paths without a phone or privileged setup."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
parser=argparse.ArgumentParser();parser.add_argument('--busybox',required=True);args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
p=root/'tools/ufs-filesystem-worker.sh'
assert p.is_file(),'Missing fixed filesystem worker entry point'
with tempfile.TemporaryDirectory(prefix='shiba-fs-entry-') as tmp:
 q=Path(tmp)/'worker.sh';code=p.read_text().replace('/bin/busybox',args.busybox)
 for name in ('policy','transaction','device'):
  code=code.replace('/lib/ufs-filesystem-'+name+'.sh',str(root/'tools'/('ufs-filesystem-'+name+'.sh')))
 q.write_text(code)
 for argv,trial,expected in [(['unexpected'],'',64),([],'',78),([],'mainline-ufs-filesystem-v1',78)]:
  r=subprocess.run([args.busybox,'sh',str(q),*argv],env={**os.environ,'SHIBA_DEBUG_TRIAL':trial},capture_output=True,text=True,timeout=5)
  assert r.returncode==expected,(argv,trial,r.returncode,r.stdout,r.stderr)
  if trial:assert 'gate=root-kernel' in r.stderr,r.stderr
print(json.dumps({'cases':3,'actual_entry_refusal':True,'scope':'arguments/cohort/host kernel reject before device setup'}))
