"""Worker identity/retirement parsing; public proc frames only, no target."""
from pathlib import Path
import json
import sys

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
try:
    from shiba_ufs_reopen import parse_retirement, retirement_query
except ImportError:
    raise AssertionError('Independent reopen retirement consumer is missing') from None

def proc(state='Z',tick=456,pid=123):
    fields=['0']*50;fields[0]=state;fields[1]='1';fields[19]=str(tick)
    return f'{pid} (sh) '+' '.join(fields)
def frame(process='absent',active=0):
    return ('SHIBA_UFS_REOPEN_RETIRED_V1\n7.3.0-rc7-shiba-ufs-restore1\n'+process+f'\nactive_helpers={active}\nSHIBA_UFS_REOPEN_RETIRED_END\n').encode()

assert parse_retirement(frame(),123,'456')
assert parse_retirement(frame(proc()),123,'456')
assert not parse_retirement(frame(proc('S')),123,'456')
assert not parse_retirement(frame(active=1),123,'456')
checks=4
for raw,pid,tick in [(frame(proc(tick=457)),123,'456'),(frame(proc(pid=124)),123,'456'),
                     (frame(),123,'0456'),(frame(),True,'456'),
                     (frame().replace(b'active_helpers=0',b'active_helpers=00'),123,'456'),
                     (frame()+b'extra\n',123,'456')]:
    try:parse_retirement(raw,pid,tick)
    except ValueError:checks+=1
    else:raise AssertionError('Malformed/stale retirement accepted')
query=retirement_query(123)
assert '/proc/123/stat' in query and '/libexec/ufs-image-restore-preflight.sh' in query
assert 'ufs_reopen_map_absent' in query and 'ufs_reopen_mount_absent' in query
assert 'ufs_reopen_path_mount_absent "$ur_work"' in query and 'ufs_reopen_restore_idle' in query
assert all(word not in query for word in ('kill ', 'umount ', ' close ', 'luksFormat','chmod',' rm '))
print(json.dumps({'passed':True,'controls':checks,'scope':'actual strict independent process identity parser; query inspected only, not executed on device'}))
