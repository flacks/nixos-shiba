"""Inspect an owned UART reader without opening its serial descriptor.

Root inspection proves current process/FD/log identity, not lossless reception.
The owner can then read an exact private log prefix and check observed kernels.
Frozen approval and physical Fastboot/UART correlation belong to the caller.
"""
from pathlib import Path
from contextlib import contextmanager
import argparse
import json
import math
import os
import re
import select
import stat
import sys
import time

from shiba_ufs_filesystem_host import _record, _require, _sha, _integer
from shiba_ufs_observe import PROFILES, parse_proc_stat


@contextmanager
def _directory(folder):
    descriptor=os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        info=os.fstat(descriptor)
        owner=int(os.environ.get('SUDO_UID',os.getuid()))
        _require(stat.S_IMODE(info.st_mode)==0o700 and info.st_uid in (os.getuid(),owner),
                 'Private UART directory identity changed')
        yield descriptor,info
    finally:os.close(descriptor)


@contextmanager
def _regular(directory,name,owner,maximum):
    metadata=os.open(name,os.O_PATH|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=directory)
    stream=None
    try:
        info=os.fstat(metadata)
        _require(stat.S_ISREG(info.st_mode) and info.st_uid==owner and
                 stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1 and
                 0<=info.st_size<=maximum,'Private UART file metadata changed')
        stream=os.open('/proc/self/fd/'+str(metadata),os.O_RDONLY|os.O_CLOEXEC)
        yield stream,info
    finally:
        if stream is not None:os.close(stream)
        os.close(metadata)


def _metadata(directory,name,owner):
    with _regular(directory,name,owner,4096) as (stream,initial):
        data=os.read(stream,4097)
        final=os.fstat(stream)
        _require(len(data)==initial.st_size and all(getattr(initial,key)==getattr(final,key)
                 for key in ('st_dev','st_ino','st_uid','st_mode','st_size','st_mtime_ns')),
                 'UART metadata changed while reading')
        return _record(data)


def _flags(path):
    data=path.read_text()
    _require(len(data)<=4096,'Oversized reader FD info')
    values=re.findall(r'^flags:\s*([0-7]{1,16})$',data,re.M)
    _require(len(values)==1,'Missing or ambiguous reader FD flags')
    return int(values[0],8)


def _number(value):
    return type(value) in (int,float) and math.isfinite(value)


def inspect_capture(folder,plan_sha256,*,minimum_remaining=0,test_pty=False,clock=time.monotonic):
    _require(os.geteuid()==0 and _sha(plan_sha256),'Root/plan binding required for reader inspection')
    _require(type(test_pty) is bool and _number(minimum_remaining) and 0<=minimum_remaining<=5400,
             'Invalid expected capture mode/budget')
    folder=Path(folder)
    with _directory(folder) as (directory,owned):
        _require(not (folder/'uart-reader-result.json').exists(),'Reader has a terminal receipt')
        attempt=_metadata(directory,'capture-attempt.json',owned.st_uid)
        identity=_metadata(directory,'uart-reader.json',owned.st_uid)
        state=_metadata(directory,'uart-state.json',owned.st_uid)
        _require(attempt.get('plan_sha256')==identity.get('plan_sha256')==state.get('plan_sha256')==plan_sha256 and
                 attempt.get('test_pty') is test_pty,'Capture plan/mode changed')
        pid=identity.get('pid');serial_fd=identity.get('fd');log_fd=identity.get('log_fd')
        for value in (pid,serial_fd,log_fd):_integer(value,1,9999999)
        _require(serial_fd!=log_fd and state.get('pid')==pid and state.get('start_tick')==identity.get('start_tick'),
                 'Reader identity disagrees across records')
        pattern=r'/dev/pts/[0-9]+' if test_pty else r'/dev/ttyUSB[0-9]+'
        device=identity.get('device')
        _require(type(device) is str and re.fullmatch(pattern,device) and attempt.get('device')==device and
                 identity.get('baud')==115200 and identity.get('serial_bytes_written')==0,
                 'Reader device or receive mode changed')
        started=identity.get('started_monotonic');deadline=identity.get('deadline_monotonic');now=clock()
        stamp=state.get('monotonic')
        _require(all(_number(value) for value in (started,deadline,now,stamp,attempt.get('seconds'))) and
                 0<deadline-started<=5400 and math.isclose(deadline-started,attempt['seconds'],rel_tol=0,abs_tol=1e-6) and
                 started<=stamp<=now<deadline and now-stamp<=2.5 and deadline-now>=minimum_remaining,
                 'Stale or insufficient capture window')
        cap=identity.get('byte_limit');_integer(cap,1,67108864)
        _require(type(attempt.get('byte_limit')) is int and attempt['byte_limit']==cap,'Capture byte cap changed')
        process=Path('/proc')/str(pid)
        pidfd=os.pidfd_open(pid)
        try:
            _require(not select.select([pidfd],[],[],0)[0],'Reader is terminal')
            observed=parse_proc_stat((process/'stat').read_bytes().removesuffix(b'\n'),pid)
            _require(str(observed['start_tick'])==identity.get('start_tick') and
                     observed['parent']==identity.get('parent_pid') and observed['state'] not in 'ZXxTt',
                     'Reader process identity/state changed')
            group=identity.get('process_group');_integer(group,1,9999999)
            uid_rows=re.findall(r'^Uid:[ \t]+([0-9]+)[ \t]+([0-9]+)[ \t]+([0-9]+)[ \t]+([0-9]+)$',
                                (process/'status').read_text(),re.M)
            _require(os.getpgid(pid)==group and uid_rows==[('0','0','0','0')] and
                     Path(os.readlink(process/'exe')).resolve()==Path(sys.executable).resolve(),
                     'Reader group, credentials or interpreter changed')
            arguments=[os.fsdecode(value) for value in (process/'cmdline').read_bytes().split(b'\0') if value]
            collector=Path(__file__).resolve().with_name('shiba_uart_capture.py')
            _require(len(arguments)==(12 if test_pty else 11) and arguments[1]=='-B' and
                     Path(arguments[2]).resolve()==collector and Path(arguments[3]).resolve()==folder.resolve() and
                     arguments[4]==device and arguments[5]=='--seconds' and float(arguments[6])==attempt['seconds'] and
                     arguments[7]=='--byte-limit' and int(arguments[8])==cap and
                     arguments[9]=='--plan-sha256' and arguments[10]==plan_sha256 and
                     (not test_pty or arguments[-1]=='--test-pty'),'Reader command does not bind this capture')
            serial=(process/'fd'/str(serial_fd)).stat()
            node=os.stat(device,follow_symlinks=False)
            _require(stat.S_ISCHR(serial.st_mode) and stat.S_ISCHR(node.st_mode) and
                     (serial.st_dev,serial.st_ino,serial.st_rdev)==(node.st_dev,node.st_ino,node.st_rdev) and
                     _flags(process/'fdinfo'/str(serial_fd)) & os.O_ACCMODE==os.O_RDONLY,
                     'Reader serial FD changed or is not read-only')
            log=(process/'fd'/str(log_fd)).stat()
            _require(stat.S_ISREG(log.st_mode) and log.st_uid==owned.st_uid and
                     stat.S_IMODE(log.st_mode)==0o600 and log.st_nlink==1 and
                     log.st_dev==identity.get('log_dev')==state.get('log_dev') and
                     log.st_ino==identity.get('log_inode')==state.get('log_inode') and
                     _flags(process/'fdinfo'/str(log_fd)) & os.O_ACCMODE==os.O_WRONLY,
                     'Reader log FD identity changed')
            named=os.stat('uart-screen.private.log',dir_fd=directory,follow_symlinks=False)
            _require((named.st_dev,named.st_ino)==(log.st_dev,log.st_ino),'Reader no longer owns named log')
            _integer(state.get('bytes'),0,cap)
            _require(state['bytes']<=log.st_size<cap and not select.select([pidfd],[],[],0)[0],
                     'Reader log is inconsistent, exhausted or terminal')
            checked=clock()
            _require(_number(checked) and now<=checked<deadline and checked-stamp<=2.5 and
                     deadline-checked>=minimum_remaining and not select.select([pidfd],[],[],0)[0],
                     'Capture proof expired during inspection')
            return {'kind':'shiba-uart-live-v1','live':True,'plan_sha256':plan_sha256,'pid':pid,
                    'start_tick':identity['start_tick'],'checked_monotonic':checked,'deadline_monotonic':deadline,
                    'log_dev':log.st_dev,'log_inode':log.st_ino,'log_owner':owned.st_uid,
                    'end_offset':log.st_size,'byte_limit':cap}
        finally:os.close(pidfd)


def read_slice(folder,proof,start):
    _require(type(proof) is dict and proof.get('kind')=='shiba-uart-live-v1' and
             proof.get('live') is True,'Invalid UART snapshot identity')
    end=proof.get('end_offset');_integer(end,0,67108864);_integer(start,0,end)
    with _directory(folder) as (directory,owned):
        with _regular(directory,'uart-screen.private.log',owned.st_uid,67108864) as (stream,info):
            _require((info.st_dev,info.st_ino,info.st_uid)==(proof.get('log_dev'),proof.get('log_inode'),proof.get('log_owner')) and
                     info.st_size>=end,'UART log inode/prefix changed')
            os.lseek(stream,start,os.SEEK_SET)
            data=bytearray()
            while len(data)<end-start:
                block=os.read(stream,min(65536,end-start-len(data)))
                _require(block,'Short UART snapshot')
                data.extend(block)
            _require(os.fstat(stream).st_size>=end,'UART prefix was truncated')
            return bytes(data)


def kernel_sequence(raw,attempted_roles):
    _require(type(raw) is bytes and 1<=len(raw)<=67108864 and raw.endswith(b'\n'),
             'Incomplete UART interval')
    _require(type(attempted_roles) is list and 1<=len(attempted_roles)<=4 and
             attempted_roles[0]=='restore' and all(type(role) is str and role in PROFILES for role in attempted_roles),
             'Invalid submitted kernel role sequence')
    pattern=rb'^Linux version ([A-Za-z0-9_.+-]{1,96})(?=[ \t\r\n])'
    observed=[match[1].decode('ascii') for match in re.finditer(pattern,raw,re.M)]
    # Canonical records are exact. Count malformed stems too: a bare/tab/control
    # delimiter must not hide a stock kernel behind an ignored producer row.
    producers=re.findall(rb'Linux[\x00-\x20]*version',raw,re.I)
    _require(observed and len(producers)==len(observed) and
             observed[0]==PROFILES['restore']['release'],'Missing or malformed original-gate kernel interval')
    remaining=iter(PROFILES[role]['release'] for role in attempted_roles)
    for release in observed:
        _require(any(candidate==release for candidate in remaining),'Unsubmitted or unexpected kernel observed')
    return observed


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder');parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--minimum-remaining',type=float,default=0)
    parser.add_argument('--test-pty',action='store_true')
    options=parser.parse_args()
    try:value=inspect_capture(options.folder,options.plan_sha256,minimum_remaining=options.minimum_remaining,test_pty=options.test_pty)
    except (ValueError,OSError) as error:
        print(type(error).__name__,file=sys.stderr);return 1
    print(json.dumps(value,separators=(',',':'),sort_keys=True));return 0


if __name__=='__main__':raise SystemExit(main())
