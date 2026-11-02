"""Strict report/frame parsing; public records only, no transport or device I/O."""
from pathlib import Path
import copy
import json
import sys

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
try:
    from shiba_ufs_reopen import parse_result, parse_frame
except ImportError:
    raise AssertionError('Read-only reopen report consumer is missing') from None

def encode(value):return (json.dumps(value,separators=(',',':'))+'\n').encode('ascii')

result=dict(kind='ufs-reopen',trial='mainline-ufs-image-restore-v1',worker_pid=123,start_tick='456',
    preparation_exit=0,before_exit=0,transaction_exit=0,cleanup_exit=0,after_exit=0,work_cleanup_exit=0,
    wrong_key_rejected=1,unlocked=1,fsck_ok=1,payload_matches=1,mapping_closed=1,
    expected_sha256='c'*64,before_sha256='c'*64,after_sha256='c'*64,write_commands=0,
    ciphertext_unchanged=True,accepted=True)
claim=dict(kind='ufs-reopen-claim',worker_pid=123,start_tick='456',expected_sha256='c'*64)
checks=0
def refused(call):
    global checks
    try:call()
    except (ValueError,UnicodeError):checks+=1;return
    raise AssertionError('Invalid report accepted')

assert parse_result(encode(result))==result;checks+=1
for field,value in [('trial','other'),('worker_pid',True),('start_tick','0456'),
                    ('write_commands',1),('before_sha256','d'*64),('after_sha256','d'*64),
                    ('cleanup_exit',37),('work_cleanup_exit',1),('wrong_key_rejected',0),
                    ('accepted',1),('ciphertext_unchanged',False),('extra',True)]:
    changed=result|{field:value};refused(lambda:parse_result(encode(changed)))
refused(lambda:parse_result(encode(result).replace(b'"accepted":true',b'"accepted":true,"accepted":true')))
refused(lambda:parse_result(encode(result)+b'\n'))
failed=result|dict(transaction_exit=1,unlocked=0,fsck_ok=0,payload_matches=0,accepted=False)
assert parse_result(encode(failed))==failed;checks+=1
unclean=result|dict(cleanup_exit=37,mapping_closed=0,after_exit=-1,after_sha256='',ciphertext_unchanged=False,accepted=False)
assert parse_result(encode(unclean))==unclean;checks+=1
def frame(value=result,identity=claim,rc=0):
    return b'SHIBA_UFS_REOPEN_RESULT_V1\n'+f'exit={rc}\n'.encode()+encode(identity)+encode(value)+b'SHIBA_UFS_REOPEN_RESULT_END\n'
assert parse_frame(frame(),'c'*64)==result;checks+=1
assert parse_frame(frame(failed,rc=1),'c'*64)==failed;checks+=1
for raw,expected in [(frame(),'d'*64),(frame(rc=1),'c'*64),(frame(rc=137),'c'*64),
                     (frame(identity=claim|{'worker_pid':124}),'c'*64),
                     (frame(identity=claim|{'start_tick':'457'}),'c'*64),
                     (frame(identity=claim|{'extra':True}),'c'*64),
                     (frame().replace(b'exit=0',b'exit=00'),'c'*64),
                     (frame()+b'extra\n','c'*64)]:
    refused(lambda:parse_frame(raw,expected))
print(json.dumps({'passed':True,'controls':checks,'scope':'actual strict report/foreground-exit/claim parser; no device or process-retirement claim'}))
