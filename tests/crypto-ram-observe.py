"""Terminal worker receipts must be complete, consistent and unambiguous."""
from pathlib import Path
import importlib.util
import base64
import json
import sys

root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'tools'))
path=root/'tools/shiba_crypto_ram_host.py'
assert path.is_file(), 'Crypto RAM host observer is missing'
spec=importlib.util.spec_from_file_location('crypto_observe',path)
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
good=dict(trial='mainline-ram-crypto-80',preparation_exit=0,transaction_exit=0,
          cleanup_exit=0,after_exit=0,accepted=True)
frame=lambda value:json.dumps(value,separators=(',',':'))+'\n'
assert h.parse_result(frame(good))==good
failed={**good,'transaction_exit':1,'accepted':False}
assert h.parse_result(frame(failed))==failed
for wrong in [
    {**good,'trial':'other'}, {**good,'cleanup_exit':1}, {**good,'accepted':1},
    {**good,'transaction_exit':True}, {**good,'preparation_exit':1},
    {**good,'extra':0}, {**good,'accepted':False},
    {**failed,'transaction_exit':-1}, {**failed,'after_exit':9},
]:
    try:h.parse_result(frame(wrong))
    except ValueError:pass
    else:raise AssertionError(wrong)
for wrong in [frame(good).rstrip('\n'),frame(good)+frame(good),
              frame(good).replace('"accepted":true','"accepted":false,"accepted":true')]:
    try:h.parse_result(wrong)
    except ValueError:pass
    else:raise AssertionError(wrong)
print('Crypto terminal receipt:14 positive/negative cases passed')

blob=b'\0\0\0\x0bssh-ed25519\0\0\0\x20'+b'X'*32
key='ssh-ed25519 '+base64.b64encode(blob).decode()
prefix=(f'Linux version {h.RELEASE} (fixture)\nSHIBA_MAINLINE_VARIANT variant={h.VARIANT}\n'
        f'SHIBA_MAINLINE_INIT_REACHED trial={h.TRIAL} release={h.RELEASE}\n'
        f'SHIBA_DEBUG_SSH_HOST_KEY trial={h.TRIAL} key={key} root@fixture\n')
supervisor=f'SHIBA_RAM_CRYPTO_SUPERVISOR trial={h.TRIAL} pid=42\n'
started=f'SHIBA_RAM_CRYPTO_STARTED trial={h.TRIAL}\n'
complete=f'SHIBA_RAM_CRYPTO_COMPLETE trial={h.TRIAL} accepted=true preparation=0 transaction=0 cleanup=0 after=0\n'
events=h.worker_events((prefix+supervisor+started+complete).encode())
assert events==dict(pid=42,started=True,result=good)
assert h.worker_events((prefix+supervisor+started).encode())==dict(pid=42,started=True,result=None)
assert h.worker_events((prefix+supervisor+started+complete).encode()[:-1]) is None
for wrong in [supervisor+supervisor+started+complete,complete+supervisor+started,
              supervisor.replace('pid=42','pid=0')+started+complete,
              supervisor+started+complete.replace('cleanup=0','cleanup=1'),
              supervisor+started+complete.replace(h.TRIAL,'other')]:
    try:h.worker_events((prefix+wrong).encode())
    except ValueError:pass
    else:raise AssertionError(wrong)
print('Crypto UART worker lifecycle framing checks passed')

sample=dict(kind='shiba-crypto-sample-v1',trial=h.TRIAL,release=h.RELEASE,worker_pid=42,
            worker_alive=0,loop_bound=0,mapper_present=0,mount_present=0,
            mount_ns_match=1,ufs_nodes=66,ufs_bad=0,stable=1,result=good)
assert h.parse_sample(frame(sample),42)==sample
pending={**sample,'worker_alive':1,'loop_bound':1,'result':None}
assert h.parse_sample(frame(pending),42)==pending
for wrong in [{**sample,'worker_pid':43},{**sample,'release':'stock'},
              {**sample,'ufs_nodes':65},{**sample,'ufs_bad':1},
              {**sample,'mount_ns_match':0},{**sample,'loop_bound':True},
              {**sample,'stable':2},{**sample,'extra':0}]:
    try:h.parse_sample(frame(wrong),42)
    except ValueError:pass
    else:raise AssertionError(wrong)
assert 'worker_pid=42' in h.make_query(42)
for bad in [0,-1,True,'42; reboot']:
    try:h.make_query(bad)
    except ValueError:pass
    else:raise AssertionError(bad)
print('Crypto read-only sample schema and PID binding checks passed')

expected={'partitions':{('boot_b' if i==23 else f'part{i}'):f'sda{i}' for i in range(1,63)}}
inventory=f'SHIBA_UFS_INVENTORY_BEGIN trial={h.TRIAL} disks=4\n'
for name in ['sda','sdb','sdc','sdd']:
    inventory+=f'SHIBA_UFS_BLOCK trial={h.TRIAL} name={name} ro=1 start512=0 size512=10000000 partname=-\n'
for label,node in expected['partitions'].items():
    size=131072 if label=='boot_b' else 8
    inventory+=f'SHIBA_UFS_BLOCK trial={h.TRIAL} name={node} ro=1 start512=8 size512={size} partname={label}\n'
inventory+=f'SHIBA_UFS_INVENTORY_END trial={h.TRIAL} bad=0\n'
proof=f'SHIBA_UFS_READ_PROOF trial={h.TRIAL} partition=boot_b bytes=65536 reads=2 direct=1 sha256={h.BOOT_B_SHA256}\n'
result=h.ufs_proof((prefix+inventory+proof).encode(),expected)
assert result['partitions']==62 and result['nodes']==66 and result['direct_reads']==2
assert h.ufs_proof((prefix+inventory).encode(),expected) is None
for wrong in [inventory.replace('ro=1','ro=0',1)+proof,
              inventory.replace('partname=part1\n','partname=part2\n')+proof,
              inventory+proof.replace(h.BOOT_B_SHA256,'0'*64),inventory+proof+proof]:
    try:h.ufs_proof((prefix+wrong).encode(),expected)
    except ValueError:pass
    else:raise AssertionError(wrong)
print('Crypto UFS association/read proof cases passed; Android geometry is not asserted')

import shiba_watchdog_observe as watchdog
def watchdog_pair(cs,feeds):
    result=''
    for value in [cs,cs+200]:
        fields=dict(release=h.RELEASE,uptime=f'{value//100}.{value%100:02d}',fd3='/dev/watchdog0',
                    identity='S3C2410 Watchdog',nowayout=1,timeout=60,state='active',timeleft=58,
                    stable=1,owner_pid=1,owned=1,feeding=1,feeds=feeds,uptime_cs=value-100,
                    deadline_cs=90000,timeleft_before=55,timeleft_after=60,reason='running')
        result+='SHIBA_WATCHDOG_SAMPLE_BEGIN\n'+''.join(f'{k}={v}\n' for k,v in fields.items())+'SHIBA_WATCHDOG_SAMPLE_END\n'
    return result
assert len(watchdog.parse_pair(watchdog_pair(20000,40),release=h.RELEASE))==2
try:watchdog.parse_pair(watchdog_pair(20000,40))
except ValueError:pass
else:raise AssertionError('Legacy watchdog profile accepted crypto release')
print('Crypto watchdog profile binding passed')
