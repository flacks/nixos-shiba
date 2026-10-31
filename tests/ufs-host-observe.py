"""Worker-shaped UART/proc frames; no live target, key exchange or device I/O."""
from pathlib import Path
import base64
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import shiba_ufs_observe as observe

checks = []
blob = b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20'+b'c'*32
key = 'ssh-ed25519 '+base64.b64encode(blob).decode()


def uart(role,extra=''):
    profile = observe.PROFILES[role]
    return ('Linux version '+profile['release']+' fixture\n'+
        'SHIBA_MAINLINE_VARIANT variant='+profile['trial']+'\n'+
        'SHIBA_MAINLINE_INIT_REACHED trial='+profile['trial']+' release='+profile['release']+'\n'+
        'SHIBA_DEBUG_SSH_HOST_KEY trial='+profile['trial']+' key='+key+'\n'+extra).encode()


def proc(pid,state='S',comm='init'):
    return str(pid)+' ('+comm+') '+state+' '+' '.join(['0']*18+['123']+['0']*30)


def snapshot(role):
    return ('SHIBA_UFS_HOST_COHORT_V1\n'+observe.PROFILES[role]['release']+'\n100.25 99.00\n'+
        proc(1)+'\n/dev/watchdog0\nowner_pid=1\nowned=1\nfeeding=1\nfeeds=10\n'+
        'uptime_cs=10020\ndeadline_cs=91000\ntimeleft_before=55\ntimeleft_after=60\nreason=running\n'+
        'SHIBA_UFS_HOST_COHORT_END\n').encode()


def refused(label,invoke):
    try:
        invoke()
    except ValueError:
        checks.append(label)
    else:
        raise AssertionError('Accepted invalid observation: '+label)


for role in observe.PROFILES:
    result = observe.parse_cohort(snapshot(role),uart(role),role,'a'*64)
    assert result['cohort']['profile'] == role and result['cohort']['pid1_start_tick'] == 123
    assert result['cohort']['uptime_seconds'] == 100
    assert result['feed_remaining_centiseconds'] == 80975
    checks.append('complete '+role+' cohort, UART key and PID1 watchdog snapshot')
    for label,raw in (
        ('wrong owner',snapshot(role).replace(b'owner_pid=1',b'owner_pid=2')),
        ('not feeding',snapshot(role).replace(b'feeding=1',b'feeding=0')),
        ('zero feed readback',snapshot(role).replace(b'timeleft_after=60',b'timeleft_after=0')),
        ('falling feed readback',snapshot(role).replace(b'timeleft_before=55',b'timeleft_before=58').replace(b'timeleft_after=60',b'timeleft_after=57')),
        ('wrong FD',snapshot(role).replace(b'/dev/watchdog0',b'/dev/null')),
        ('expired deadline',snapshot(role).replace(b'deadline_cs=91000',b'deadline_cs=10000')),
        ('stale status',snapshot(role).replace(b'uptime_cs=10020',b'uptime_cs=9000')),
        ('duplicate status',snapshot(role).replace(b'owned=1\n',b'owned=1\nowned=0\n')),
        ('partial frame',snapshot(role)[:-1]),
        ('extra frame',snapshot(role)+snapshot(role)),
        ('wrong release',snapshot(role).replace(observe.PROFILES[role]['release'].encode(),b'wrong')),
        ('PID1 zombie',snapshot(role).replace(proc(1).encode(),proc(1,'Z').encode())),
    ):
        refused(role+' '+label,lambda raw=raw:observe.parse_cohort(raw,uart(role),role,'a'*64))
    refused(role+' duplicate UART key',lambda:observe.parse_cohort(snapshot(role),uart(role)+
        ('SHIBA_DEBUG_SSH_HOST_KEY trial='+observe.PROFILES[role]['trial']+' key='+key+'\n').encode(),role,'a'*64))
    refused(role+' invalid nonce',lambda:observe.parse_cohort(snapshot(role),uart(role),role,'A'*64))
    good = snapshot(role).replace(b'timeleft_before=55',b'timeleft_before=60').replace(b'timeleft_after=60',b'timeleft_after=59')
    observe.parse_cohort(good,uart(role),role,'a'*64)
    checks.append(role+' valid whole-second60-to59 readback')
    assert observe.worker_pid(uart(role),role) is None
    event='SHIBA_UFS_WORKER_STARTED trial='+observe.PROFILES[role]['trial']+' pid=123\n'
    assert observe.worker_pid(uart(role,event),role) == 123
    refused(role+' duplicate worker admission',lambda:observe.worker_pid(uart(role,event+event),role))
    refused(role+' malformed worker producer',lambda:observe.worker_pid(uart(role,' '+event),role))
    checks.append(role+' unique current worker PID from UART')
for state in ('absent',proc(123,'Z'),proc(123,'S')):
    raw=('SHIBA_UFS_HOST_RETIRED_V1\n'+observe.PROFILES['restore']['release']+'\n'+state+
         '\nactive_helpers=0\nSHIBA_UFS_HOST_RETIRED_END\n').encode()
    assert observe.parse_retirement(raw,123) == (state in ('absent',proc(123,'Z')))
    assert observe.parse_retirement(raw.replace(b'active_helpers=0',b'active_helpers=1'),123) is False
    checks.append('restore retirement '+state.split(' ')[0])
refused('proc PID mismatch',lambda:observe.parse_proc_stat(proc(124).encode(),123))
refused('truncated proc tail',lambda:observe.parse_proc_stat(
    ('123 (fixture) S '+' '.join(['0']*18+['123'])).encode(),123))
assert observe.parse_proc_stat(proc(1,comm='a tricky ) name').encode(),1)['start_tick'] == 123
checks.append('proc comm containing closing parenthesis and spaces')
actual = observe.parse_proc_stat(Path('/proc/self/stat').read_bytes().removesuffix(b'\n'),os.getpid())
assert actual['pid'] == os.getpid() and actual['parent'] == os.getppid() and actual['start_tick'] > 0
checks.append('actual host self proc stat layout')
print(json.dumps({'controls_passed':len(checks),
                  'scope':'worker-shaped UART/proc/watchdog models and actual host self stat; no SSH authentication, target retirement or device proof'}))
