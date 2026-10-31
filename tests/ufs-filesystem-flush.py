"""Compile actual flush helper; only private adapter responses execute."""
from pathlib import Path
import json
import subprocess
import tempfile
root=Path(__file__).resolve().parents[1]
source=root/'tools/shiba-ufs-fs-flush.c'
assert source.is_file(),'Missing checked physical-filesystem flush helper'
with tempfile.TemporaryDirectory(prefix='shiba-fs-flush-') as tmp:
 p=Path(tmp);production=p/'flush'
 flags=['cc','-std=c11','-Wall','-Wextra','-Werror','-O2']
 subprocess.run(flags+[str(source),'-o',str(production)],check=True)
 for extra in ([],['/dev/sda']):
  r=subprocess.run([str(production),*extra],capture_output=True,text=True)
  assert r.returncode==1 and '"gate":"cohort"' in r.stdout,r
 out=p/'adapter'
 subprocess.run(flags+['-fsanitize=undefined','-fno-sanitize-recover=undefined',str(root/'tests/ufs-filesystem-flush.c'),'-o',str(out)],check=True)
 subprocess.run([str(out)],check=True)
print(json.dumps({'actual_C_flush_adapter':True,'physical_IO':False}))
