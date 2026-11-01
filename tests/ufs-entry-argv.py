#!/usr/bin/env python3
"""Execute the real entry shell with kernel argv; fixed downstream exec is modeled."""
from pathlib import Path
import json
import os
import shlex
import subprocess
import sys
import tempfile

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
ENTRIES={'ufs-image-restore-init.sh':'mainline-ufs-image-restore-v1',
         'ufs-filesystem-init.sh':'mainline-ufs-filesystem-v1'}


def main():
    checks=0
    with tempfile.TemporaryDirectory(prefix='shiba-init-argv-') as temporary:
        home=Path(temporary);stub=home/'downstream.py'
        stub.write_text('import json,os,sys\nprint(json.dumps(dict(arguments=sys.argv[1:],trial=os.environ.get("SHIBA_DEBUG_TRIAL"),watchdog=os.environ.get("SHIBA_DEBUG_WATCHDOG"),softlockup=os.environ.get("softlockup_panic"))))\n')
        for name,trial in ENTRIES.items():
            source=(ROOT/'tools'/name).read_text()
            fixed='exec /bin/sh /libexec/ufs-debug-init.sh'
            if source.count(fixed)!=1:raise AssertionError('Fixed downstream entry moved')
            # Only the absolute exec target is adapted. The production guard,
            # argument handling and export statements execute in the real shell.
            code=source.replace(fixed,'exec '+shlex.quote(sys.executable)+' '+shlex.quote(str(stub))+' /libexec/ufs-debug-init.sh')
            for args in ([],['kasan_multi_shot'],['unknown-boot-flag','--device=/must-not-forward']):
                env=os.environ|{'SHIBA_DEBUG_TRIAL':'untrusted-old-value','SHIBA_DEBUG_WATCHDOG':'untrusted-old-value','softlockup_panic':'1'}
                result=subprocess.run(['/bin/sh','-c',code,name,*args],env=env,capture_output=True,text=True,timeout=5)
                if result.returncode!=0:raise AssertionError((name,args,'Kernel argv killed init',result.returncode,result.stderr))
                value=json.loads(result.stdout)
                if value!={'arguments':['/libexec/ufs-debug-init.sh'],'trial':trial,'watchdog':'core_ufs1','softlockup':'1'}:
                    raise AssertionError((name,args,value))
                checks+=1
    print(json.dumps({'controls_passed':checks,'scope':'actual production entry shell/argv/environment; fixed child process modeled; no PID1/device/worker'}))


if __name__=='__main__':main()
