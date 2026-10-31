"""Exercise actual worker orchestration with explicit device/command adapters.

No device, mapping or mount is opened. Private files hold logs and results.
"""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

parser=argparse.ArgumentParser()
parser.add_argument('--busybox',type=Path,required=True)
args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
source=root/'tools/ufs-filesystem-device.sh'
assert source.is_file(),'Missing physical filesystem worker lifecycle'
cases=('success','prepare-failure','transaction-failure','cleanup-failure','flush-failure','hash-failure','prepare-stopped','preflight-failure')
for case in cases:
    with tempfile.TemporaryDirectory(prefix='shiba-fs-worker-',dir='/dev/shm') as tmp:
        p=Path(tmp);home=p/'run/shiba-ufs-filesystem';(p/'run').mkdir()
        code=source.read_text().replace('/run/shiba-ufs-filesystem',str(home))
        shell='set -u\numask 077\nnative_bb=$1\nscenario=$2\nbb() { "$native_bb" "$@"; }\nemit() { printf \'%s\\n\' "$*" >>MARKERS; }\nSOURCE\nfscrypto_preflight() { fc_preflight_gate=model; [ "$scenario" != preflight-failure ]; }\nfscrypto_prepare() {\n    [ "$scenario" != prepare-failure ] || return 1\n    fc_before_verified=1\n    [ "$scenario" != prepare-stopped ]\n}\nfscrypto_transaction() {\n    fc_format_attempted=1\n    [ "$scenario" != transaction-failure ]\n}\nfscrypto_cleanup() {\n    printf \'cleanup\\n\' >>ORDER\n    [ "$scenario" != cleanup-failure ]\n}\nfscrypto_full_hash() {\n    [ "$1" = after ] || exit 91\n    printf \'after-hash\\n\' >>ORDER\n    [ "$scenario" != hash-failure ] || return 1\n    fc_last_sha=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\n}\nfc_exec() {\n    [ "$1" = /bin/shiba-ufs-fs-flush ] || exit 92\n    printf \'flush\\n\' >>ORDER\n    [ "$scenario" != flush-failure ] || return 1\n    printf \'{"kind":"flush","accepted":true}\\n\'\n}\nif fscrypto_main; then status=0; else status=$?; fi\nprintf \'%d\\n\' "$status"\n'
        shell=shell.replace('SOURCE',code).replace('MARKERS',shlex.quote(str(p/'markers'))).replace('ORDER',shlex.quote(str(p/'order')))
        r=subprocess.run([str(args.busybox),'sh','-c',shell,'worker',str(args.busybox),case],capture_output=True,text=True,timeout=8)
        assert r.returncode==0,(case,r.returncode,r.stdout,r.stderr)
        result=home/'result.json'
        if case=='preflight-failure':
            assert not home.exists() and r.stdout.strip()=='78'
            continue
        data=json.loads(result.read_text())
        expected=case=='success'
        assert data['accepted']==expected and r.stdout.strip()==('0' if expected else '1'),(case,data,r.stdout,r.stderr)
        order=(p/'order').read_text().splitlines()
        assert order[0]=='cleanup'
        if case in ('prepare-failure','prepare-stopped','cleanup-failure'):
            assert order==['cleanup'] and data['flush_exit']==-1 and data['after_exit']==-1,(case,data,order)
        elif case=='flush-failure':
            assert order==['cleanup','flush'] and data['after_exit']!=0
        else:
            assert order==['cleanup','flush','after-hash'],(case,order)
        if case=='transaction-failure': assert data['restoration_required'] and data['transaction_exit']!=0
        if case in ('prepare-failure','prepare-stopped'): assert not data['restoration_required'] and not data['format_attempted']
        if expected:
            digest=home/'ciphertext.sha256'
            assert digest.read_text()==data['ciphertext_sha256']+'\n' and digest.stat().st_mode&0o777==0o400
print(json.dumps({'cases':len(cases),'actual_shell_lifecycle':True,'scope':'modeled device/crypto/flush boundaries; private result files; no block device'}))
