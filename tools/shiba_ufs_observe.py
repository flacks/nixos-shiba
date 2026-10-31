"""Read-only UFS observation producers/parsers; frozen transport owns authenticity.

Parsing a modeled frame is not a live boot, SSH authentication or retirement.
Callers must bind a fresh UART slice and authenticated SSH to the boot intent.
No target command runs on import, and no target boot_id/namespaces are required.
"""
import hashlib
import re

from shiba_ufs_filesystem_host import _require, _sha, _integer
from shiba_watchdog_host import uart_host_key

PROFILES = {
    'filesystem': {'trial':'mainline-ufs-filesystem-v1','release':'7.3.0-rc7-shiba-ufs-fs1',
                   'serial':'shiba-ufs-fs1'},
    'restore': {'trial':'mainline-ufs-image-restore-v1','release':'7.3.0-rc7-shiba-ufs-restore1',
                'serial':'shiba-ufs-restore1'},
}
STATUS_KEYS = ('owner_pid','owned','feeding','feeds','uptime_cs','deadline_cs',
               'timeleft_before','timeleft_after','reason')
HELPER_DIRECTORY = '/nix/store/4w910yckac6bkljcahnnlljbbaiqxi63-extra-utils-shiba-ufs-debug/bin'
COHORT_QUERY = '''set -eu
export PATH=/bin
printf 'SHIBA_UFS_HOST_COHORT_V1\\n'
/bin/busybox uname -r
/bin/busybox cat /proc/uptime /proc/1/stat
/bin/busybox readlink /proc/1/fd/3
/bin/busybox cat /run/watchdog/status
printf 'SHIBA_UFS_HOST_COHORT_END\\n'
'''


def _profile(role):
    _require(type(role) is str and role in PROFILES, 'Unknown UFS observation role')
    return PROFILES[role]


def _frame(raw):
    _require(type(raw) is bytes and 2 <= len(raw) <= 4096 and raw.endswith(b'\n') and
             all(byte == 10 or 32 <= byte <= 126 for byte in raw), 'Incomplete or malformed observation frame')
    return raw[:-1].decode('ascii').split('\n')


def parse_proc_stat(raw, pid):
    _integer(pid,1,9999999)
    _require(type(raw) is bytes and 5 <= len(raw) <= 4096 and
             all(32 <= byte <= 126 for byte in raw), 'Malformed process stat frame')
    text = raw.decode('ascii')
    head,separator,tail = text.rpartition(') ')
    _require(separator and head.startswith(str(pid)+' ('), 'Process PID or comm frame changed')
    fields = tail.split(' ')
    _require(len(fields) >= 50 and fields[0] in tuple('RSDZTWtXxKPI') and
             all(re.fullmatch(r'-?(?:0|[1-9][0-9]{0,19})',field) for field in fields[1:]),
             'Malformed process stat fields')
    start = int(fields[19])
    _integer(start,1,2**64-1)
    parent = int(fields[1])
    _integer(parent,0,9999999)
    return {'pid':pid,'state':fields[0],'parent':parent,'start_tick':start}


def _decimal(value):
    _require(re.fullmatch(r'0|[1-9][0-9]{0,19}',value), 'Noncanonical decimal observation')
    return int(value)


def _centiseconds(value):
    _require(re.fullmatch(r'(?:0|[1-9][0-9]{0,6})\.[0-9]{2}',value), 'Malformed uptime observation')
    seconds,fraction = value.split('.')
    return int(seconds)*100+int(fraction)


def _uart(raw, role):
    profile = _profile(role)
    _require(type(raw) is bytes and len(raw) <= 32*1024*1024, 'Oversized UART observation')
    try:
        key = uart_host_key(raw,release=profile['release'],trial=profile['trial'],variant=profile['trial'])
    except RuntimeError as error:
        raise ValueError(str(error)) from error
    _require(key is not None, 'No complete UART-pinned SSH identity')
    text = raw.decode(errors='replace').replace('\r\n','\n')
    banner = re.search(r'^Linux version '+re.escape(profile['release'])+r'(?=\s|$)',text,re.M)
    text = text[banner.start():]
    next_kernel = text.find('\nLinux version ')
    if next_kernel >= 0:
        text = text[:next_kernel+1]
    return key,text


def parse_cohort(raw, uart, role, boot_nonce):
    profile = _profile(role)
    _require(_sha(boot_nonce), 'Invalid boot nonce')
    key,unused = _uart(uart,role)
    lines = _frame(raw)
    _require(len(lines) == 15 and lines[0] == 'SHIBA_UFS_HOST_COHORT_V1' and
             lines[-1] == 'SHIBA_UFS_HOST_COHORT_END' and lines[1] == profile['release'],
             'Cohort frame/release changed')
    times = lines[2].split(' ')
    _require(len(times) == 2, 'Malformed uptime pair')
    now = _centiseconds(times[0])
    _centiseconds(times[1])
    process = parse_proc_stat(lines[3].encode('ascii'),1)
    _require(process['parent'] == 0 and process['state'] not in 'ZXx' and lines[4] == '/dev/watchdog0',
             'PID1/watchdog descriptor identity changed')
    status = {}
    for key_name,line in zip(STATUS_KEYS,lines[5:14]):
        name,separator,value = line.partition('=')
        _require(separator and name == key_name, 'Watchdog status fields changed')
        status[name] = value if name == 'reason' else _decimal(value)
    _require(status['owner_pid'] == status['owned'] == status['feeding'] == 1 and
             status['reason'] == 'running' and status['feeds'] > 0 and
             abs(status['uptime_cs'] - now) <= 1000 and
             0 < status['deadline_cs'] - now <= 90000 and
             0 <= status['timeleft_before'] <= 60 and 55 <= status['timeleft_after'] <= 60 and
             (status['timeleft_after'] >= 59 or status['timeleft_after'] > status['timeleft_before']),
             'Stale, stopped or inconsistent PID1 watchdog ownership')
    _integer(now//100,0,850)
    return {'cohort':{'profile':role,'boot_nonce':boot_nonce,
                     'host_key_sha256':hashlib.sha256(key.encode('ascii')).hexdigest(),
                     'uptime_seconds':now//100,'pid1_start_tick':process['start_tick']},
            'feed_remaining_centiseconds':status['deadline_cs']-now,'watchdog':status}


def worker_pid(raw, role):
    profile = _profile(role)
    unused,text = _uart(raw,role)
    topic = 'SHIBA_UFS_WORKER_STARTED'
    producers = [(index,line) for index,line in enumerate(text.split('\n')) if topic in line]
    _require(len(producers) <= 1, 'Ambiguous worker admission')
    if not producers:
        return None
    position,line = producers[0]
    match = re.fullmatch(topic+' trial='+re.escape(profile['trial'])+r' pid=([1-9][0-9]{0,6})',line)
    init = 'SHIBA_MAINLINE_INIT_REACHED trial='+profile['trial']+' release='+profile['release']
    _require(match is not None and position > text.split('\n').index(init), 'Malformed or pre-init worker admission')
    pid = int(match[1])
    _integer(pid,2,9999999)
    return pid


def retirement_query(pid):
    _integer(pid,2,9999999)
    return '''set -eu
export PATH=/bin
test "$(/bin/busybox uname -r)" = 7.3.0-rc7-shiba-ufs-restore1
restore=$(/bin/busybox readlink -f /bin/shiba-ufs-image-restore)
receive=$(/bin/busybox readlink -f /bin/shiba-ufs-image-receive)
test "$restore" = QUALIFIED/shiba-ufs-image-restore
test "$receive" = QUALIFIED/shiba-ufs-image-receive
printf 'SHIBA_UFS_HOST_RETIRED_V1\\n'
/bin/busybox uname -r
if test -r /proc/PID/stat; then /bin/busybox cat /proc/PID/stat; else printf 'absent\\n'; fi
active=0
for item in /proc/[0-9]*; do
    if ! IFS= read -r comm <"$item/comm"; then
        test ! -e "$item" || exit 1
        continue
    fi
    if executable=$(/bin/busybox readlink "$item/exe" 2>/dev/null); then
        case "$executable" in
            "$restore"|"$receive"|"$restore (deleted)"|"$receive (deleted)") active=$((active+1));;
            *) test "$comm" != shiba-ufs-image || active=$((active+1));;
        esac
    elif test "$comm" = shiba-ufs-image; then
        state=
        if test -r "$item/status"; then
            while read -r field value rest; do
                case "$field" in State:) state=$value; break;; esac
            done <"$item/status"
        fi
        # A zombie has completed this synchronous C producer. An unreadable
        # live/unknown helper candidate is ambiguity, never proof of absence.
        test "$state" = Z || active=$((active+1))
    fi
done
printf 'active_helpers=%s\\nSHIBA_UFS_HOST_RETIRED_END\\n' "$active"
'''.replace('PID',str(pid)).replace('QUALIFIED',HELPER_DIRECTORY)


def parse_retirement(raw, pid):
    _integer(pid,2,9999999)
    lines = _frame(raw)
    _require(len(lines) == 5 and lines[0] == 'SHIBA_UFS_HOST_RETIRED_V1' and
             lines[-1] == 'SHIBA_UFS_HOST_RETIRED_END' and lines[1] == PROFILES['restore']['release'],
             'Restore retirement frame changed')
    label,separator,value = lines[3].partition('=')
    _require(separator and label == 'active_helpers', 'Missing helper process scan')
    active = _decimal(value)
    _integer(active,0,9999999)
    retired = lines[2] == 'absent'
    if not retired:
        retired = parse_proc_stat(lines[2].encode('ascii'),pid)['state'] == 'Z'
    return retired and active == 0
