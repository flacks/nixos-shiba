"""Read-only observation of the RAM crypto worker; shared transport owns host setup."""
import json
import os
from pathlib import Path
import re
import time
import shiba_watchdog_host as transport
import shiba_watchdog_observe as watchdog
from shiba_ufs_backup import run as process_run

TRIAL = VARIANT = 'mainline-ram-crypto-80'
RELEASE = '7.3.0-rc7-shiba-crypto-ram1'
PROFILE = dict(trial=TRIAL, release=RELEASE, variant=VARIANT,
               serial='shiba-crypto80', alias=VARIANT)
BOOT_B_SHA256 = 'cb1765804524c15479e1a3e88447d1d30ba8fba56154a5c6ee38bde105a2723d'

QUERY = r'''set -eu
worker_pid=PID_TOKEN
result() {
    if [ -f /run/shiba-crypto-ram/result.json ]; then cat /run/shiba-crypto-ram/result.json
    else printf null; fi
}
before=$(result)
release=$(uname -r)
case "$release" in ''|*[!A-Za-z0-9_.+-]*) exit 1 ;; esac
loop_bound=0; [ ! -e /sys/block/loop0/loop/backing_file ] || loop_bound=1
mapper_present=0
if [ -e /dev/mapper/shiba-ram-crypto-80 ] || [ -L /dev/mapper/shiba-ram-crypto-80 ]; then mapper_present=1; fi
for path in /sys/block/dm-*; do
    [ -d "$path" ] || continue
    name=$(cat "$path/dm/name") || exit 1
    [ "$name" != shiba-ram-crypto-80 ] || mapper_present=1
done
mount_present=$(awk '$5=="/run/shiba-crypto-ram/work" || $5=="/run/shiba-crypto-ram/mnt" {n++} END {print n ? 1 : 0}' /proc/self/mountinfo)
pid1_ns=$(readlink /proc/1/ns/mnt) || exit 1
self_ns=$(readlink /proc/self/ns/mnt) || exit 1
for ns in "$pid1_ns" "$self_ns"; do
    case "$ns" in
        mnt:\[*\]) ns_id=${ns#mnt:\[}; ns_id=${ns_id%\]}
            case "$ns_id" in ''|*[!0-9]*|0*) exit 1 ;; esac ;;
        *) exit 1 ;;
    esac
done
mount_ns_match=0
[ "$pid1_ns" != "$self_ns" ] || mount_ns_match=1
ufs_nodes=0; ufs_bad=0
for path in /sys/class/block/sd*; do
    [ -e "$path" ] || continue
    ufs_nodes=$((ufs_nodes+1))
    [ "$(cat "$path/ro")" = 1 ] || ufs_bad=$((ufs_bad+1))
done
worker_alive=0; [ ! -e "/proc/$worker_pid" ] || worker_alive=1
after=$(result)
stable=0; [ "$before" != "$after" ] || stable=1
printf '{"kind":"shiba-crypto-sample-v1","trial":"mainline-ram-crypto-80","release":"%s","worker_pid":%s,"worker_alive":%s,"loop_bound":%s,"mapper_present":%s,"mount_present":%s,"mount_ns_match":%s,"ufs_nodes":%s,"ufs_bad":%s,"stable":%s,"result":%s}\n' \
    "$release" "$worker_pid" "$worker_alive" "$loop_bound" "$mapper_present" "$mount_present" "$mount_ns_match" "$ufs_nodes" "$ufs_bad" "$stable" "$before"
'''


def unique_object(pairs):
    result = {}
    for key,value in pairs:
        if key in result:
            raise ValueError('Duplicate crypto result field')
        result[key] = value
    return result


def make_query(pid):
    if type(pid) is not int or not 1<=pid<=9999999:
        raise ValueError('Invalid worker PID')
    return QUERY.replace('PID_TOKEN',str(pid))


def parse_sample(raw,pid):
    make_query(pid)
    if (len(raw)>4096 or not raw.endswith('\n') or raw.count('\n')!=1 or
            any(c!='\n' and not 32<=ord(c)<=126 for c in raw)):
        raise ValueError('Incomplete crypto sample')
    data=json.loads(raw,object_pairs_hook=unique_object)
    flags={'worker_alive','loop_bound','mapper_present','mount_present','mount_ns_match','stable'}
    fields=flags|{'kind','trial','release','worker_pid','ufs_nodes','ufs_bad','result'}
    if (not isinstance(data,dict) or set(data)!=fields or data['kind']!='shiba-crypto-sample-v1' or
            data['trial']!=TRIAL or data['release']!=RELEASE or
            type(data['worker_pid']) is not int or data['worker_pid']!=pid):
        raise ValueError('Wrong crypto sample identity/schema')
    if any(type(data[key]) is not int or data[key] not in (0,1) for key in flags):
        raise ValueError('Invalid crypto sample flag')
    if (type(data['ufs_nodes']) is not int or data['ufs_nodes']!=66 or
            type(data['ufs_bad']) is not int or data['ufs_bad']!=0 or data['mount_ns_match']!=1):
        raise ValueError('Physical UFS or mount namespace check failed')
    if data['result'] is not None:
        data['result']=parse_result(json.dumps(data['result'])+'\n')
    return data


def parse_result(raw):
    if (len(raw)>1024 or not raw.endswith('\n') or raw.count('\n')!=1 or
            any(c!='\n' and not 32<=ord(c)<=126 for c in raw)):
        raise ValueError('Incomplete crypto terminal record')
    data=json.loads(raw,object_pairs_hook=unique_object)
    fields={'trial','preparation_exit','transaction_exit','cleanup_exit','after_exit','accepted'}
    if not isinstance(data,dict) or set(data)!=fields or data['trial']!=TRIAL or type(data['accepted']) is not bool:
        raise ValueError('Wrong crypto terminal schema or trial')
    for key in fields-{'trial','accepted'}:
        if type(data[key]) is not int or data[key] not in ({-1,0,1} if key=='transaction_exit' else {0,1}):
            raise ValueError('Invalid crypto exit status')
    if (data['preparation_exit']==1)!=(data['transaction_exit']==-1):
        raise ValueError('Crypto preparation/transaction contradiction')
    passed=all(data[key]==0 for key in fields-{'trial','accepted'})
    if data['accepted']!=passed:
        raise ValueError('Crypto acceptance contradicts terminal statuses')
    return data


def mainline_lines(raw):
    if transport.uart_host_key(raw,release=RELEASE,trial=TRIAL,variant=VARIANT) is None:
        return None
    text=raw.decode(errors='replace').replace('\r\n','\n')
    start=re.search(r'^Linux version '+re.escape(RELEASE)+r'(?=\s|$)',text,re.M).start()
    text=text[start:]
    stop=text.find('\nLinux version ')
    if stop>=0:text=text[:stop+1]
    if not text.endswith('\n'):return None
    return text[:-1].split('\n')


def worker_events(raw):
    lines=mainline_lines(raw)
    if lines is None:return None
    init_position=lines.index('SHIBA_MAINLINE_INIT_REACHED trial='+TRIAL+' release='+RELEASE)
    topics={'supervisor':'SHIBA_RAM_CRYPTO_SUPERVISOR',
            'started':'SHIBA_RAM_CRYPTO_STARTED','complete':'SHIBA_RAM_CRYPTO_COMPLETE'}
    found={}
    for index,line in enumerate(lines):
        if 'SHIBA_RAM_CRYPTO_REFUSED' in line:
            raise ValueError('Target refused RAM crypto worker')
        for name,topic in topics.items():
            if topic in line:
                if name in found or index<=init_position or not line.startswith(topic+' '):
                    raise ValueError('Duplicate or malformed worker lifecycle record')
                found[name]=(index,line)
    pid=None; started=False; result=None
    if 'supervisor' in found:
        match=re.fullmatch(topics['supervisor']+' trial='+TRIAL+r' pid=([1-9][0-9]{0,6})',found['supervisor'][1])
        if not match:raise ValueError('Invalid worker supervisor identity')
        pid=int(match[1])
    if 'started' in found:
        if found['started'][1]!=topics['started']+' trial='+TRIAL:
            raise ValueError('Invalid worker start identity')
        started=True
    if 'complete' in found:
        match=re.fullmatch(topics['complete']+' trial='+TRIAL+
                           r' accepted=(true|false) preparation=([01]) transaction=(-1|[01]) cleanup=([01]) after=([01])',
                           found['complete'][1])
        if not match or not started or pid is None or any(
                found[name][0]>=found['complete'][0] for name in ['supervisor','started']):
            raise ValueError('Invalid or misordered worker completion')
        result=parse_result(json.dumps(dict(trial=TRIAL,accepted=match[1]=='true',
                    preparation_exit=int(match[2]),transaction_exit=int(match[3]),
                    cleanup_exit=int(match[4]),after_exit=int(match[5])))+'\n')
    return dict(pid=pid,started=started,result=result)


def ufs_proof(raw,expected):
    mapping=expected.get('partitions') if isinstance(expected,dict) else None
    if (not isinstance(mapping,dict) or len(mapping)!=62 or len(set(mapping.values()))!=62 or
            'boot_b' not in mapping or any(not isinstance(label,str) or not isinstance(node,str) or
              not re.fullmatch(r'[A-Za-z0-9_.-]+',label) or not re.fullmatch(r'sd[a-d][1-9][0-9]{0,2}',node)
              for label,node in mapping.items())):
        raise ValueError('Invalid expected Android partition associations')
    lines=mainline_lines(raw)
    if lines is None:return None
    init_position=lines.index('SHIBA_MAINLINE_INIT_REACHED trial='+TRIAL+' release='+RELEASE)
    topics=['SHIBA_UFS_INVENTORY_BEGIN','SHIBA_UFS_INVENTORY_END','SHIBA_UFS_BLOCK','SHIBA_UFS_READ_PROOF']
    records={topic:[] for topic in topics}
    for index,line in enumerate(lines):
        if 'SHIBA_UFS_ERROR' in line:raise ValueError('Target UFS probe failed')
        for topic in topics:
            if re.search(re.escape(topic)+r'(?=\W|$)',line):
                if index<=init_position or not line.startswith(topic+' '):
                    raise ValueError('Pre-init or malformed UFS producer record')
                records[topic].append((index,line))
    for topic in [topics[0],topics[1],topics[3]]:
        if len(records[topic])>1:raise ValueError('Duplicate UFS proof marker')
    if not records[topics[0]]:
        if any(records.values()):raise ValueError('UFS records precede inventory')
        return None
    begin,begin_line=records[topics[0]][0]
    if begin_line!=topics[0]+' trial='+TRIAL+' disks=4':raise ValueError('Wrong UFS inventory identity')
    if not records[topics[1]]:return None
    end,end_line=records[topics[1]][0]
    if end<=begin or end_line!=topics[1]+' trial='+TRIAL+' bad=0':raise ValueError('UFS inventory rejected')
    nodes={};partitions={};disks=set()
    pattern=re.compile(topics[2]+' trial='+TRIAL+r' name=(sd[a-d](?:[1-9][0-9]{0,2})?) ro=([01]) start512=(0|[1-9][0-9]{0,14}) size512=([1-9][0-9]{0,14}) partname=([A-Za-z0-9_.-]+)')
    for position,line in records[topics[2]]:
        match=pattern.fullmatch(line)
        if not match or not begin<position<end:raise ValueError('Invalid UFS block record')
        node,ro,start,size,label=match.groups()
        if ro!='1' or node in nodes:raise ValueError('Writable or duplicate UFS node')
        nodes[node]=dict(start512=int(start),size512=int(size))
        if len(node)==3:
            if label!='-' or start!='0':raise ValueError('Invalid whole-LUN record')
            disks.add(node)
        else:
            if label in partitions:raise ValueError('Duplicate UFS label')
            partitions[label]=node
    if disks!={'sda','sdb','sdc','sdd'} or len(nodes)!=66 or partitions!=mapping:
        raise ValueError('UFS nodes do not match Android associations')
    if nodes[mapping['boot_b']]['size512']!=131072:raise ValueError('Wrong boot_b size')
    if not records[topics[3]]:return None
    position,line=records[topics[3]][0]
    proof=topics[3]+' trial='+TRIAL+' partition=boot_b bytes=65536 reads=2 direct=1 sha256='+BOOT_B_SHA256
    if position<=end or line!=proof:raise ValueError('Wrong direct boot_b read proof')
    return dict(accepted=True,nodes=66,partitions=62,direct_reads=2,bytes_per_read=65536,
                sha256=BOOT_B_SHA256,scope='Android label/node associations and RO read proof; geometry not compared')


def collect(artifacts,make_ssh,still_same,deadline,*,runner=process_run,
            clock=time.monotonic,sleeper=time.sleep):
    artifacts=Path(artifacts)
    expected=json.loads((artifacts/'expected-partitions.json').read_text(),object_pairs_hook=unique_object)
    fd=os.open(artifacts/'crypto-observations.private.jsonl',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    saved=None;watchdog_samples=[];last_watchdog=None
    with os.fdopen(fd,'w') as journal:
        def query(command,kind):
            remaining=deadline-clock()
            if remaining<12 or not still_same():
                raise RuntimeError('Crypto observation deadline or USB identity failed')
            response=runner(make_ssh(command),timeout=min(12,remaining),text=True)
            journal.write(json.dumps(dict(kind=kind,host_monotonic=clock(),exit=response.returncode,
                                          stdout=response.stdout,stderr=response.stderr))+'\n')
            journal.flush()
            if response.returncode or clock()>=deadline or not still_same():
                raise RuntimeError('Crypto SSH observation failed')
            return response.stdout
        def observe_watchdog():
            nonlocal last_watchdog
            pair=watchdog.parse_pair(query(watchdog.QUERY,'watchdog'),release=RELEASE)
            for item in pair:
                if item['stable']:
                    if watchdog_samples and (item['observed_cs']<=watchdog_samples[-1]['observed_cs'] or
                            item['feeds']<watchdog_samples[-1]['feeds'] or
                            item['deadline_cs']!=watchdog_samples[-1]['deadline_cs']):
                        raise ValueError('Watchdog observation regressed')
                    watchdog_samples.append(item)
            last_watchdog=clock()
        def save_result(value):
            nonlocal saved
            if saved is not None:
                if value!=saved:raise ValueError('Worker terminal result changed')
                return
            output=os.open(artifacts/'crypto-worker-result.json',os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
            with os.fdopen(output,'w') as stream:
                json.dump(value,stream,indent=2);stream.write('\n')
            saved=value
        for _ in range(128):
            if deadline-clock()<12 or not still_same():
                raise RuntimeError('Crypto observation deadline or USB identity failed')
            raw=(artifacts/'uart-screen.private.log').read_bytes()
            events=worker_events(raw)
            if events is None or events['pid'] is None:
                sleeper(5);continue
            if last_watchdog is None:observe_watchdog()
            sample=parse_sample(query(make_query(events['pid']),'crypto-sample'),events['pid'])
            if not sample['stable']:
                sleeper(5);continue
            value=sample['result']
            if value is None:
                if not sample['worker_alive']:
                    query('cat /run/crypto-ram-worker.log','worker-log')
                    raise ValueError('Worker retired without a terminal result')
                sleeper(5);continue
            save_result(value)
            if not value['accepted']:
                query('cat /run/crypto-ram-worker.log','worker-log')
                raise ValueError('RAM crypto worker failed')
            if any(sample[key] for key in ['loop_bound','mapper_present','mount_present']):
                raise ValueError('Worker acceptance contradicts cleanup readback')
            if sample['worker_alive']:
                sleeper(5);continue
            if events['result'] is not None and events['result']!=value:
                raise ValueError('UART and SSH worker results disagree')
            ufs=ufs_proof(raw,expected)
            if events['result'] is None or ufs is None:
                sleeper(5);continue
            if clock()-last_watchdog>=5:observe_watchdog()
            if len(watchdog_samples)>=2:
                first,last=watchdog_samples[0],watchdog_samples[-1]
                if last['observed_cs']-first['observed_cs']>=500 and last['feeds']>first['feeds']:
                    query('cat /run/crypto-ram-worker.log','worker-log')
                    return dict(accepted=True,trial=TRIAL,kernel_release=RELEASE,worker_pid=events['pid'],
                                worker_retired=True,worker_result=value,cleanup_readback=sample,ufs=ufs,
                                watchdog=dict(samples=len(watchdog_samples),feed_increase=last['feeds']-first['feeds'],
                                              span_cs=last['observed_cs']-first['observed_cs']),
                                scope='UART/SSH terminal agreement, retired worker, absent RAM resources, RO UFS/read proof and active PID1 feeding')
            sleeper(5)
    raise RuntimeError('Bounded crypto observations did not establish completion')


def main():
    return transport.main(profile=PROFILE,observer=collect,observation_field='ram_crypto_observation')


if __name__=='__main__':
    raise SystemExit(main())
