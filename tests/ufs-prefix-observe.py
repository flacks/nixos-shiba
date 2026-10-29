"""Reject incomplete or contradictory write/restore receipts at the host boundary."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / 'tools/shiba_ufs_prefix.py'
assert path.exists(), 'Missing complete write/flush/restore receipt validator'
spec = importlib.util.spec_from_file_location('prefix_observe', path)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.path.insert(0, str(path.parent))
trial = 'mainline-ufs-bounded-write-73'
release = '7.3.0-rc7-shiba-ufs-prefix1'
full = '1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478'
worker = dict(trial=trial, before_exit=0, transaction_exit=0, after_exit=0, accepted=True)
phases = [('original-read',0x88),('pattern-write',0x8a),('pattern-flush',0x35),('pattern-read',0x88),('restore-write',0x8a),('restore-flush',0x35),('restore-read',0x88)]
commands=[]
for phase,opcode in phases:
    cdb = bytes([opcode])+bytes(9) if opcode==0x35 else bytes([opcode,0])+(153478).to_bytes(8,'big')+(16).to_bytes(4,'big')+bytes(2)
    commands.append(dict(kind='sg-io',phase=phase,cdb=cdb.hex(),ioctl_rc=0,errno=0,status=0,masked_status=0,msg_status=0,host_status=0,driver_status=0,info=0,residual=0,sense_bytes=0,duration_ms=1,sense='',accepted=True))
transaction=dict(kind='transaction',partition='boot_a',native_lba=153478,native_blocks=16,bytes=65536,original_matches=1,write_attempted=1,pattern_written=1,pattern_flushed=1,pattern_matches=1,restore_written=1,restore_flushed=1,restore_matches=1,interrupted=0,accepted=True)
rows=[worker,*commands,transaction]
encode=lambda value: '\n'.join(json.dumps(v,separators=(',',':')) for v in value)+'\n'
assert m.parse_result(encode(rows))['accepted'] is True
cases=1
def reject(value):
    global cases
    try: m.parse_result(encode(value))
    except ValueError: pass
    else: raise AssertionError('Accepted incomplete/failed receipt: '+repr(value))
    cases+=1
for field in ('accepted','before_exit','transaction_exit','after_exit','trial'):
    value=copy.deepcopy(rows);value[0][field]=False if field=='accepted' else 'foreign' if field=='trial' else 1;reject(value)
for field in ('original_matches','pattern_written','pattern_flushed','pattern_matches','restore_written','restore_flushed','restore_matches','interrupted','native_lba','native_blocks','bytes','partition'):
    value=copy.deepcopy(rows);value[-1][field]=1 if field=='interrupted' else 'boot_b' if field=='partition' else 0;reject(value)
for index in range(1,8):
    for field in ('ioctl_rc','errno','status','masked_status','msg_status','host_status','driver_status','info','residual','sense_bytes','sense','cdb','accepted'):
        value=copy.deepcopy(rows);value[index][field]=False if field=='accepted' else '01' if field in ('sense','cdb') else 1;reject(value)
value=copy.deepcopy(rows);value[1]['status']=False;reject(value)
reject(rows[:-1]);reject(rows+[transaction]);reject([worker,*reversed(commands),transaction])
duplicate=encode(rows).replace('"accepted":true','"accepted":true,"accepted":false',1)
try: m.parse_result(duplicate)
except ValueError: cases+=1
else: raise AssertionError('Duplicate JSON keys accepted')
record='SHIBA_UFS_PREFIX_RECORD trial='+trial+' '
hash_line=lambda phase:record+f'SHIBA_UFS_PREFIX_HASH phase={phase} partition=boot_a bytes=67108864 direct=1 ro=1 sha256={full}'
lines=[f'Linux version {release} test',f'SHIBA_MAINLINE_INIT_REACHED trial={trial} release={release}',f'SHIBA_UFS_PREFIX_STARTED trial={trial}',f'SHIBA_UFS_PREFIX_WRITER_BEGIN trial={trial}',f'SHIBA_UFS_PREFIX_WRITER_RETURN trial={trial} rc=0',hash_line('before'),*[record+json.dumps(v,separators=(',',':')) for v in rows[1:]],hash_line('after'),f'SHIBA_UFS_PREFIX_COMPLETE trial={trial} accepted=true before=0 transaction=0 after=0']
uart=('\n'.join(lines)+'\n').encode()
assert m.observe(uart)['receipt']==m.parse_result(encode(rows))
assert m.observe(uart[:-2]) is None
assert m.observe(b'') is None
for before,after in [('accepted=true before=0','accepted=false before=0'),(full,'f'*64),('rc=0','rc=1'),('partition=boot_a bytes=67108864','partition=boot_b bytes=67108864')]:
    try: m.observe(uart.replace(before.encode(),after.encode()))
    except ValueError: cases+=1
    else: raise AssertionError(('Accepted contradictory UART',before))
try:m.observe(uart+lines[-1].encode()+b'\n')
except ValueError:cases+=1
else:raise AssertionError('Duplicate terminal result accepted')
assert m.observe(uart.replace(release.encode(),b'7.3.0-rc7-shiba-ufsro3')) is None
for control in ('\v','\f','\x1e'):
    try:m.observe(uart.replace(b'\nSHIBA_UFS_PREFIX_STARTED',control.encode()+b'SHIBA_UFS_PREFIX_STARTED'))
    except ValueError:cases+=1
    else:raise AssertionError('Non-newline UART framing accepted')
    try:m.parse_result(encode(rows).replace('\n{',control+'{',1))
    except ValueError:cases+=1
    else:raise AssertionError('Non-newline SSH framing accepted')
for extra in (f'SHIBA_UFS_PREFIX_WRITER_RETURN trial={trial} rc=1',hash_line('after').replace(full,'f'*64)):
    try:m.observe(uart+extra.encode()+b'\n')
    except ValueError:cases+=1
    else:raise AssertionError('Contradictory extra producer record accepted')
with tempfile.TemporaryDirectory(prefix='shiba-prefix-receipt-') as tmp:
    artifact=Path(tmp)
    (artifact/'uart-screen.private.log').write_bytes(uart)
    calls=[]
    def command(remote):
        calls.append(remote)
        return [sys.executable,'-c','import sys;sys.stdout.write(sys.argv[1])',encode(rows)]
    result=m.collect(artifact,command,lambda:True,time.monotonic()+5)
    assert result['accepted'] and len(calls)==1
    observation=artifact/'ufs-prefix-read.private.json'
    assert observation.exists(), 'Keep the raw read result independently of transaction acceptance'
    saved=json.loads(observation.read_text())
    assert saved['kind']=='unvalidated-ssh-read' and saved['exit_code']==0
    assert saved['stdout']==encode(rows) and saved['stderr']==''
    assert observation.stat().st_mode & 0o777 == 0o600
    observation.unlink()
    assert calls[0]=='cat /run/ufs-prefix/result.json /run/ufs-prefix/transaction.jsonl'
    assert json.loads((artifact/'ufs-prefix-result.json').read_text())==result
    assert (artifact/'ufs-prefix-result.json').stat().st_mode & 0o777 == 0o600
    try:m.collect(artifact,command,lambda:False,time.monotonic()+5)
    except ValueError:cases+=1
    else:raise AssertionError('Changed interface accepted')
    assert len(calls)==1
    (artifact/'ufs-prefix-result.json').unlink()
    failed=copy.deepcopy(rows);failed[-1]['accepted']=False
    def failed_command(remote):
        return [sys.executable,'-c','import sys;sys.stdout.write(sys.argv[1])',encode(failed)]
    try:m.collect(artifact,failed_command,lambda:True,time.monotonic()+5)
    except ValueError:cases+=1
    else:raise AssertionError('Failed restoration accepted by collector')
    assert not (artifact/'ufs-prefix-result.json').exists()
    assert json.loads(observation.read_text())['stdout']==encode(failed)
    observation.unlink()
    checks=[0]
    def changed_after_ssh():
        checks[0]+=1
        return checks[0]==1
    try:m.collect(artifact,command,changed_after_ssh,time.monotonic()+5)
    except ValueError:cases+=1
    else:raise AssertionError('Interface change after SSH accepted')
    assert not (artifact/'ufs-prefix-result.json').exists()
    observation.unlink()
    clock=[0.]
    original_observe=m.observe
    def late_observe(raw):
        result=original_observe(raw)
        clock[0]=11.
        return result
    with patch.object(m,'time',SimpleNamespace(monotonic=lambda:clock[0],sleep=time.sleep)),patch.object(m,'observe',late_observe):
        try:m.collect(artifact,command,lambda:True,10.)
        except ValueError:cases+=1
        else:raise AssertionError('UART completion after deadline accepted')
    assert not (artifact/'ufs-prefix-result.json').exists()
with tempfile.TemporaryDirectory(prefix='shiba-prefix-failed-read-') as tmp:
    artifact=Path(tmp)
    aborted=dict(trial=trial,before_exit=1,transaction_exit=-1,after_exit=-1,accepted=False)
    partial=encode([aborted])
    error='cat: /run/ufs-prefix/transaction.jsonl: No such file or directory\n'
    def incomplete_command(remote):
        return [sys.executable,'-c','import sys;sys.stdout.write(sys.argv[1]);sys.stderr.write(sys.argv[2]);sys.exit(1)',partial,error]
    try:m.collect(artifact,incomplete_command,lambda:True,time.monotonic()+5)
    except ValueError:cases+=1
    else:raise AssertionError('Preflight-aborted transaction accepted')
    observation=artifact/'ufs-prefix-read.private.json'
    assert observation.exists(), 'Preserve partial worker result and missing-transaction error'
    saved=json.loads(observation.read_text())
    assert saved['exit_code']==1 and saved['stdout']==partial and saved['stderr']==error
    assert saved['kind']=='unvalidated-ssh-read'
    assert observation.stat().st_mode & 0o777 == 0o600
    assert not (artifact/'ufs-prefix-result.json').exists()
print(json.dumps(dict(cases=cases, complete_command_receipt=True, UART_and_SSH_agree=True, no_hardware=True)))
