"""Finite exclusive RX-only UART worker; importing it performs no I/O.

The frozen controller owns approval, USB/UART correlation and boot offsets.
Counters are diagnostics: some USB drivers report zeros even while receiving.
Run as a dedicated child; Linux parent-death signalling is process-wide.
"""
from pathlib import Path
import argparse
import array
import ctypes
import errno
import fcntl
import json
import math
import os
import re
import select
import signal
import stat
import sys
import termios
import time


def require(condition,message):
    if not condition:raise ValueError(message)


def write_all(descriptor,data):
    remaining=memoryview(data)
    while remaining:
        count=os.write(descriptor,remaining)
        if not count:raise OSError(errno.EIO,'Zero-length log write')
        remaining=remaining[count:]


def holders(device_number):
    owners=set()
    for process in Path('/proc').iterdir():
        if not process.name.isdecimal():continue
        try:
            for opened in (process/'fd').iterdir():
                try:
                    info=opened.stat()
                    if stat.S_ISCHR(info.st_mode) and info.st_rdev==device_number:
                        owners.add(int(process.name))
                except OSError as error:
                    if error.errno not in (errno.ENOENT,errno.ESRCH,errno.EBADF):raise
        except OSError as error:
            if error.errno not in (errno.ENOENT,errno.ESRCH):raise
    return owners


def counters(descriptor):
    values=array.array('i',[0]*20)
    try:fcntl.ioctl(descriptor,0x545D,values,True)  # TIOCGICOUNT; no serial TX.
    except OSError as error:return {'available':False,'errno':error.errno}
    names=('cts','dsr','rng','dcd','rx','tx','frame','overrun','parity','brk','buf_overrun')
    return {'available':True,**dict(zip(names,values))}


def capture(folder,device,seconds,byte_limit,plan_sha256,*,test_pty=False):
    require(type(seconds) in (int,float) and math.isfinite(seconds) and 0<seconds<=5400,
            'Capture duration must be finite and at most5400s')
    require(type(byte_limit) is int and 1<=byte_limit<=67108864,'Capture byte cap changed')
    require(type(plan_sha256) is str and re.fullmatch('[0-9a-f]{64}',plan_sha256),'Invalid capture plan binding')
    pattern=r'/dev/pts/[0-9]+' if test_pty else r'/dev/ttyUSB[0-9]+'
    require(type(device) is str and re.fullmatch(pattern,device),'Unexpected serial path')
    require(os.geteuid()==0,'Exclusive holder inspection requires root')
    folder=Path(folder)
    require(folder.is_absolute(),'Capture directory must be absolute')
    directory=os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
    serial=log=None
    try:
        info=os.fstat(directory)
        owner=int(os.environ.get('SUDO_UID',os.getuid()))
        require(stat.S_IMODE(info.st_mode)==0o700 and info.st_uid in (os.getuid(),owner),
                'Capture directory ownership/mode changed')
    except BaseException:
        os.close(directory)
        raise

    def publish(name,value,*,replace=False,sync=True):
        pending='.'+name+'.pending'
        descriptor=os.open(pending,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,
                           0o600,dir_fd=directory)
        try:
            os.fchown(descriptor,info.st_uid,info.st_gid)
            write_all(descriptor,(json.dumps(value,separators=(',',':'),sort_keys=True)+'\n').encode('ascii'))
            if sync:os.fsync(descriptor)
        finally:os.close(descriptor)
        if replace:
            os.replace(pending,name,src_dir_fd=directory,dst_dir_fd=directory)
        else:
            os.link(pending,name,src_dir_fd=directory,dst_dir_fd=directory,follow_symlinks=False)
            os.unlink(pending,dir_fd=directory)
        if sync:os.fsync(directory)

    try:
        publish('capture-attempt.json',{'plan_sha256':plan_sha256,'device':device,
            'seconds':seconds,'byte_limit':byte_limit,'test_pty':test_pty})
    except BaseException:
        os.close(directory)
        raise  # No device open, no prior result/log replacement on reuse.
    stopped=[None]
    def stopping(signum,frame):stopped[0]=signum
    signal.signal(signal.SIGTERM,stopping)
    signal.signal(signal.SIGINT,stopping)
    parent=os.getppid()
    started=time.monotonic()
    total=chunks=0
    before=after={'available':False}
    reason='setup-error';errors=[];stage='parent-signal';opened=False
    try:
        require(parent!=1,'Capture was orphaned before setup')
        libc=ctypes.CDLL(None,use_errno=True)
        libc.prctl.argtypes=[ctypes.c_int,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_ulong]
        libc.prctl.restype=ctypes.c_int
        if libc.prctl(1,signal.SIGTERM,0,0,0):raise OSError(ctypes.get_errno(),'PR_SET_PDEATHSIG')
        require(os.getppid()==parent,'Capture parent changed during setup')
        stage='holder-preflight'
        device_info=os.lstat(device)
        require(stat.S_ISCHR(device_info.st_mode),'Serial node is not a direct character device')
        require(not holders(device_info.st_rdev),'Serial device has an existing reader')
        stage='serial-open'
        serial=os.open(device,os.O_RDONLY|os.O_NOCTTY|os.O_NONBLOCK|os.O_NOFOLLOW|os.O_CLOEXEC)
        opened=True
        current=os.fstat(serial)
        require((current.st_dev,current.st_ino,current.st_rdev)==
                (device_info.st_dev,device_info.st_ino,device_info.st_rdev),'Serial node changed during open')
        fcntl.ioctl(serial,termios.TIOCEXCL)
        require(holders(current.st_rdev)=={os.getpid()},'Serial holder changed before exclusivity')
        original=termios.tcgetattr(serial)
        attributes=termios.tcgetattr(serial)
        attributes[0]=0;attributes[1]=0
        attributes[2]=termios.CS8|termios.CLOCAL|termios.CREAD;attributes[3]=0
        attributes[4]=attributes[5]=termios.B115200
        attributes[6][termios.VMIN]=1;attributes[6][termios.VTIME]=0
        termios.tcsetattr(serial,termios.TCSANOW,attributes)
        stage='log-open'
        log=os.open('uart-screen.private.log',os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW|os.O_CLOEXEC,
                    0o600,dir_fd=directory)
        os.fchown(log,info.st_uid,info.st_gid)
        log_info=os.fstat(log)
        before=counters(serial)
        started=time.monotonic();deadline=started+seconds
        identity={'pid':os.getpid(),'fd':serial,'log_fd':log,'device':device,
            'start_tick':Path('/proc/self/stat').read_text().split()[21],'parent_pid':parent,
            'process_group':os.getpgrp(),'plan_sha256':plan_sha256,'baud':115200,
            'serial_open_flags':fcntl.fcntl(serial,fcntl.F_GETFL),
            'log_dev':log_info.st_dev,'log_inode':log_info.st_ino,
            'started_monotonic':started,'deadline_monotonic':deadline,'byte_limit':byte_limit,
            'original_termios_flags':original[:6],'configured_termios_flags':attributes[:6],
            'counters_before':before,'reader_owner':'agent','serial_bytes_written':0}
        publish('uart-reader.json',identity)
        next_state=started
        while True:
            now=time.monotonic()
            if os.getppid()!=parent:reason='parent-exit';break
            if stopped[0] is not None:reason='signal-stop';break
            try:os.stat('uart-stop',dir_fd=directory,follow_symlinks=False)
            except FileNotFoundError:pass
            else:reason='stop-request';break
            if now>=deadline:reason='time-limit';break
            if total>=byte_limit:reason='byte-limit';break
            if now>=next_state:
                publish('uart-state.json',{'pid':os.getpid(),'start_tick':identity['start_tick'],
                    'plan_sha256':plan_sha256,'monotonic':now,'bytes':total,'chunks':chunks,
                    'log_dev':log_info.st_dev,'log_inode':log_info.st_ino,'counters':counters(serial)},
                    replace=True,sync=False)
                next_state=now+1
            stage='select'
            ready,unused,exceptional=select.select([serial],[],[],min(.25,deadline-now))
            if not ready:continue
            stage='read'
            try:data=os.read(serial,min(65536,byte_limit-total))
            except BlockingIOError:continue
            if not data:reason='eof';break
            stage='log-write'
            write_all(log,data)
            total+=len(data);chunks+=1
    except Exception as error:
        reason=stage+'-error'
        errors.append({'stage':stage,'error':type(error).__name__,'errno':getattr(error,'errno',None)})
    finally:
        if serial is not None:after=counters(serial)
        if log is not None:
            try:os.fsync(log)
            except OSError as error:errors.append({'stage':'log-fsync','errno':error.errno})
        for descriptor in (log,serial):
            if descriptor is not None:
                try:os.close(descriptor)
                except OSError as error:errors.append({'stage':'close','errno':error.errno})
        # No serial write, tcflush, BREAK, DTR/RTS operation or termios restore.
        result={'plan_sha256':plan_sha256,'bytes':total,'chunks':chunks,'reason':reason,
            'elapsed_seconds':time.monotonic()-started,'serial_opened':opened,
            'serial_bytes_written':0,'counters_before':before,'counters_after':after,'errors':errors}
        try:publish('uart-reader-result.json',result)
        finally:os.close(directory)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder');parser.add_argument('device')
    parser.add_argument('--seconds',type=float,required=True)
    parser.add_argument('--byte-limit',type=int,required=True)
    parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--test-pty',action='store_true')
    options=parser.parse_args()
    try:
        result=capture(options.folder,options.device,options.seconds,options.byte_limit,
                       options.plan_sha256,test_pty=options.test_pty)
    except (ValueError,OSError) as error:
        print(type(error).__name__,file=sys.stderr)
        return 2
    return int(bool(result['errors']) or result['reason'] not in ('signal-stop','stop-request'))


if __name__=='__main__':raise SystemExit(main())
