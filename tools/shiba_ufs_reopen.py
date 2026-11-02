"""Read-only reopen report contracts. Parsing authorizes no target operation."""
import re

from shiba_ufs_filesystem_host import _require, _record, _integer, _boolean, _sha
from shiba_ufs_observe import _frame, _decimal, parse_proc_stat, PROFILES, HELPER_DIRECTORY

TRIAL='mainline-ufs-image-restore-v1'
EXITS=('preparation_exit','before_exit','transaction_exit','cleanup_exit','after_exit','work_cleanup_exit')
FLAGS=('wrong_key_rejected','unlocked','fsck_ok','payload_matches','mapping_closed')
FIELDS={'kind','trial','worker_pid','start_tick','expected_sha256','before_sha256',
        'after_sha256','write_commands','ciphertext_unchanged','accepted',*EXITS,*FLAGS}


def _identity(value):
    _integer(value['worker_pid'],2,9999999)
    tick=value['start_tick']
    _require(type(tick) is str and re.fullmatch(r'[1-9][0-9]{0,19}',tick) and int(tick)<2**64,
             'Malformed worker start tick')
    _require(_sha(value['expected_sha256']),'Malformed expected ciphertext digest')


def parse_result(raw):
    value=_record(raw)
    _require(set(value)==FIELDS and value['kind']=='ufs-reopen' and value['trial']==TRIAL,
             'Reopen result fields/trial changed')
    _identity(value)
    for field in EXITS:
        _integer(value[field],-1 if field in ('before_exit','transaction_exit','after_exit') else 0,255)
    for field in FLAGS:_integer(value[field],0,1)
    for field in ('ciphertext_unchanged','accepted'):_boolean(value[field])
    _integer(value['write_commands'],0,0)
    for field in ('before_sha256','after_sha256'):
        _require(value[field]=='' or _sha(value[field]),'Malformed full ciphertext digest')
    if value['preparation_exit']!=0:
        _require(all(value[field]==-1 for field in ('before_exit','transaction_exit','after_exit')),
                 'Operation preceded preparation')
    if value['before_exit']==0:
        _require(value['before_sha256']==value['expected_sha256'],'Initial ciphertext differs from checkpoint')
    else:
        _require(value['transaction_exit']==value['after_exit']==-1,'Operation preceded verified checkpoint')
    _require(value['mapping_closed']==int(value['cleanup_exit']==0),'Inconsistent mapper cleanup report')
    if value['cleanup_exit']!=0:_require(value['after_exit']==-1,'Hash followed uncertain cleanup')
    if value['after_exit']==0:
        _require(value['after_sha256']==value['expected_sha256'],'Final ciphertext differs from checkpoint')
    unchanged=(value['before_exit']==value['after_exit']==0 and
               value['before_sha256']==value['after_sha256'])
    _require(value['ciphertext_unchanged']==unchanged,'Inconsistent ciphertext acceptance')
    accepted=all(value[field]==0 for field in EXITS) and all(value[field]==1 for field in FLAGS)
    _require(value['accepted']==accepted,'Inconsistent reopen acceptance')
    return value


def parse_frame(raw,expected):
    _require(_sha(expected) and type(raw) is bytes and 2<=len(raw)<=12288 and raw.endswith(b'\n'),
             'Invalid reopen frame')
    lines=raw.splitlines(keepends=True)
    _require(len(lines)==5 and lines[0]==b'SHIBA_UFS_REOPEN_RESULT_V1\n' and
             lines[-1]==b'SHIBA_UFS_REOPEN_RESULT_END\n' and lines[1] in (b'exit=0\n',b'exit=1\n'),
             'Malformed reopen foreground frame')
    claim=_record(lines[2]);value=parse_result(lines[3])
    _require(set(claim)=={'kind','worker_pid','start_tick','expected_sha256'} and
             claim['kind']=='ufs-reopen-claim','Malformed reopen claim')
    _identity(claim)
    _require(all(claim[field]==value[field] for field in ('worker_pid','start_tick','expected_sha256')) and
             value['expected_sha256']==expected,'Reopen worker/checkpoint identity changed')
    _require(lines[1]==(b'exit=0\n' if value['accepted'] else b'exit=1\n'),
             'Worker foreground status disagrees with report')
    return value


def retirement_query(pid):
    """Observe a completed foreground worker and all known crypto helpers.

    The existing restore preflight independently requires every storage holder
    absent. This query never tears down a resource on the target.
    """
    _integer(pid,2,9999999)
    return '''set -eu
export PATH=/bin SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1
bb() { /bin/busybox "$@"; }
uid=$(bb id -u)
test "$uid" = 0
. /lib/ufs-reopen-policy.sh
. /lib/ufs-reopen-device.sh
ufs_reopen_paths
ufs_reopen_target_ok
ufs_reopen_map_absent
ufs_reopen_mount_absent
ufs_reopen_path_mount_absent "$ur_work"
ufs_reopen_restore_idle
/bin/sh /libexec/ufs-image-restore-preflight.sh >/dev/null
for name in cryptsetup e2fsck dmsetup; do
    resolved=$(bb readlink -f "/bin/$name")
    test "$resolved" = "QUALIFIED/$name"
done
printf 'SHIBA_UFS_REOPEN_RETIRED_V1\\n'
bb uname -r
if test -r /proc/PID/stat; then
    bb cat /proc/PID/stat
else
    test ! -e /proc/PID
    printf 'absent\\n'
fi
active=0
for item in /proc/[0-9]*; do
    if ! IFS= read -r comm <"$item/comm"; then
        test ! -e "$item" || exit 1
        continue
    fi
    if executable=$(bb readlink "$item/exe" 2>/dev/null); then
        case "$executable" in
            QUALIFIED/cryptsetup|QUALIFIED/e2fsck|QUALIFIED/dmsetup|\
            'QUALIFIED/cryptsetup (deleted)'|'QUALIFIED/e2fsck (deleted)'|'QUALIFIED/dmsetup (deleted)')
                active=$((active+1)) ;;
            *) case "$comm" in cryptsetup|e2fsck|dmsetup) active=$((active+1)) ;; esac ;;
        esac
    else
        case "$comm" in
            cryptsetup|e2fsck|dmsetup)
                state=
                if test -r "$item/status"; then
                    while read -r field value rest; do
                        case "$field" in State:) state=$value; break ;; esac
                    done <"$item/status"
                fi
                test "$state" = Z || active=$((active+1)) ;;
        esac
    fi
done
printf 'active_helpers=%s\\nSHIBA_UFS_REOPEN_RETIRED_END\\n' "$active"
'''.replace('PID',str(pid)).replace('QUALIFIED',HELPER_DIRECTORY)


def parse_retirement(raw,pid,start_tick):
    _identity({'worker_pid':pid,'start_tick':start_tick,'expected_sha256':'0'*64})
    lines=_frame(raw)
    _require(len(lines)==5 and lines[0]=='SHIBA_UFS_REOPEN_RETIRED_V1' and
             lines[1]==PROFILES['restore']['release'] and lines[-1]=='SHIBA_UFS_REOPEN_RETIRED_END',
             'Malformed independent reopen retirement frame')
    label,separator,number=lines[3].partition('=')
    _require(separator and label=='active_helpers','Missing reopen helper scan')
    active=_decimal(number);_integer(active,0,9999999)
    retired=lines[2]=='absent'
    if not retired:
        process=parse_proc_stat(lines[2].encode('ascii'),pid)
        _require(process['start_tick']==int(start_tick),'Worker PID was reused')
        retired=process['state']=='Z'
    return retired and active==0
