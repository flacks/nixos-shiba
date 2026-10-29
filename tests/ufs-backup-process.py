"""An expired receive must retire its own process tree, preserving siblings."""
from pathlib import Path
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('backup',Path(__file__).parents[1]/'tools/shiba_ufs_backup.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def identity(pid):
    try:
        fields=Path(f'/proc/{pid}/stat').read_text().split()
        return fields[21],fields[2]
    except FileNotFoundError:return None
with tempfile.TemporaryDirectory(prefix='shiba-backup-process-') as tmp:
    marker=Path(tmp)/'children.json'
    child_code='import time;time.sleep(30)'
    parent_code=("import subprocess,sys,time,os,json;from pathlib import Path;"
                 "c=subprocess.Popen([sys.executable,'-c',"+repr(child_code)+"]);"
                 "pids=[os.getpid(),c.pid];"
                 "records={str(p):Path(f'/proc/{p}/stat').read_text().split()[21] for p in pids};"
                 "Path("+repr(str(marker))+").write_text(json.dumps(records));time.sleep(30)")
    sibling=subprocess.Popen([sys.executable,'-c',child_code])
    records={}
    try:
        try:m.run([sys.executable,'-c',parent_code],timeout=1)
        except subprocess.TimeoutExpired:pass
        else:raise AssertionError('Timeout was not enforced')
        assert marker.exists(),'Fixture did not start before timeout'
        records=json.loads(marker.read_text())
        time.sleep(.15)
        living=[int(pid) for pid,tick in records.items() if identity(pid) not in (None,(tick,'Z'))]
        assert not living,('Receive timeout left a live descendant',living)
        assert sibling.poll() is None,'Receive timeout killed unrelated sibling'
        print(json.dumps(dict(timeout_retires_process_tree=True,unrelated_sibling_preserved=True,scope='actual RTK/subprocess; disposable processes only')))
    finally:
        if marker.exists():records=json.loads(marker.read_text())
        for pid,tick in records.items():
            current=identity(pid)
            if current and current[0]==tick and current[1]!='Z':
                try:os.kill(int(pid),signal.SIGKILL)
                except ProcessLookupError:pass
        sibling.terminate();sibling.wait(timeout=3)
