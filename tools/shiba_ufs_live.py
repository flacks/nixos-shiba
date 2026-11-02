"""Live adapters for the separately frozen/approved UFS persistence packet.

Importing this module performs no I/O. Only packet dispatch may call methods;
source/PTY/model checks do not authorize any device or host network operation.
"""
from pathlib import Path
from contextlib import contextmanager
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
import time

from shiba_ufs_backup import run, sync_directory
from shiba_ufs_filesystem_host import (_require, _record, parse_filesystem_result,
    parse_restore_transaction, restore_packet)
from shiba_ufs_fastboot import FastbootSession, _output, unique_fastboot
from shiba_ufs_workflow import BOOT_PROFILES
from shiba_ufs_observe import (PROFILES, COHORT_QUERY, parse_cohort, worker_pid,
    retirement_query, parse_retirement)
from shiba_ufs_readback import parse_readback
from shiba_ufs_reopen import parse_frame as parse_reopen_frame, retirement_query as reopen_retirement_query, parse_retirement as parse_reopen_retirement
from shiba_ufs_rndis import RNDISLease
from shiba_watchdog_host import uart_host_key
from shiba_uart_proof import read_slice, kernel_sequence

ANDROID={'ro.product.device':'shiba','ro.boot.slot_suffix':'_b','ro.boot.flash.locked':'0',
         'sys.boot_completed':'1','ro.build.version.incremental':'2026102101',
         'ro.boot.bootloader':'ripcurrent-17.0-15681527'}


def private_bytes(path,data):
    _require(type(data) is bytes,'Private record must be bytes')
    descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    try:
        view=memoryview(data)
        while view:
            count=os.write(descriptor,view);_require(count>0,'Short private record write');view=view[count:]
        os.fchmod(descriptor,0o400);os.fsync(descriptor)
    finally:os.close(descriptor)
    sync_directory(Path(path).parent)


def private_json(path,value):
    private_bytes(path,(json.dumps(value,separators=(',',':'),sort_keys=True,allow_nan=False)+'\n').encode('ascii'))


def read_private(path,maximum=4096):
    metadata=os.open(path,os.O_PATH|os.O_NOFOLLOW|os.O_CLOEXEC);descriptor=None
    try:
        initial=os.fstat(metadata)
        _require(stat.S_ISREG(initial.st_mode) and initial.st_uid==os.getuid() and
                 stat.S_IMODE(initial.st_mode)==0o400 and initial.st_nlink==1 and
                 0<=initial.st_size<=maximum,'Private source/record metadata changed')
        descriptor=os.open('/proc/self/fd/'+str(metadata),os.O_RDONLY|os.O_CLOEXEC)
        data=bytearray()
        while len(data)<=maximum:
            block=os.read(descriptor,min(65536,maximum+1-len(data)))
            if not block:break
            data.extend(block)
        final=os.fstat(descriptor)
        _require(len(data)==initial.st_size and all(getattr(initial,key)==getattr(final,key) for key in
            ('st_dev','st_ino','st_mode','st_uid','st_nlink','st_size','st_mtime_ns')),'Private record changed while reading')
        return bytes(data)
    finally:
        if descriptor is not None:os.close(descriptor)
        os.close(metadata)


def capture_identity(proof):
    return {key:proof[key] for key in ('pid','start_tick','log_dev','log_inode','log_owner')}


def uart_mux_record(raw):
    """One complete firmware echo, with optional observed timestamp framing."""
    _require(type(raw) is bytes and len(raw)<=67108864,'Invalid UART prefix')
    query=b'[FB] Accept cmd:oem uart mux'
    count=raw.count(query)
    if not count:return None
    records=list(re.finditer(rb'^(?:\[[ ]{0,12}[0-9]{1,10}\.[0-9]{6}\] \[I\] )?'
        rb'\[FB\] Accept cmd:oem uart mux\r?\n',raw,re.M))
    _require(count==1 and len(records)==1,'Ambiguous, malformed or wrong UART query')
    return records[0].group(0)


class LiveIO:
    def __init__(self,runtime,plan,plan_sha256,mode,journal,*,runner=run,clock=time.monotonic,
                 lease_factory=RNDISLease,sleeper=time.sleep):
        self.runtime=Path(runtime);self.plan=plan;self.plan_sha=plan_sha256;self.mode=mode
        self.journal=journal;self.runner=runner;self.clock=clock;self.index=0;self.commands=None
        self.firmware=None
        self.lease_factory=lease_factory
        self.sleep=sleeper

    def response(self,result):
        if self.commands is None:
            self.commands=self.runtime/('commands-'+self.mode);self.commands.mkdir(mode=0o700)
        prefix=self.commands/str(self.index);self.index+=1
        _require(type(result.stdout) is bytes and type(result.stderr) is bytes and
                 len(result.stdout)<=2*1024*1024+1 and len(result.stderr)<=65536,
                 'Oversized or unexpected command output')
        private_bytes(str(prefix)+'.stdout',result.stdout);private_bytes(str(prefix)+'.stderr',result.stderr)
        private_json(str(prefix)+'.json',{'exit':result.returncode})
        return result

    def command(self,argv,timeout=10,**kwargs):
        return self.response(self.runner(argv,timeout=timeout,**kwargs))

    def android_target(self):
        result=self.command(['adb','devices'])
        _require(result.returncode==0,'ADB enumeration failed')
        text=result.stdout.decode('ascii');candidates=[]
        for line in text.splitlines():
            if not line or line=='List of devices attached':continue
            fields=line.split()
            if fields and fields[0].startswith('01234'):continue
            _require(len(fields)==2 and fields[1]=='device' and
                     re.fullmatch(r'[A-Za-z0-9]{6,64}',fields[0]),'ADB endpoint is absent or unauthorized')
            candidates.append(fields[0])
        _require(len(candidates)==1 and hashlib.sha256(candidates[0].encode()).hexdigest()==
                 self.plan['target_binding'],'Need the unique bound non-01234 Pixel')
        return candidates[0]

    def android(self):
        serial=self.android_target();properties={}
        for key,expected in ANDROID.items():
            result=self.command(['adb','-s',serial,'shell','-T','getprop',key])
            _require(result.returncode==0 and result.stdout in ((expected+'\n').encode(),(expected+'\r\n').encode()),
                     'Android baseline changed: '+key)
            properties[key]=expected
        _require(self.android_target()==serial,'Android endpoint changed during verification')
        return serial,properties

    def android_final(self):
        unused,properties=self.android()
        return {'android_b_verified':True,'properties':properties}

    def capture(self,minimum_remaining=0,*,command_timeout=5):
        _require(type(command_timeout) in (int,float) and 0<command_timeout<=5,
                 'Invalid UART proof command budget')
        result=self.command(['sudo','-n','python3','-B',str(Path(__file__).parent/'shiba_uart_proof.py'),
            str(self.runtime/'uart'),'--plan-sha256',self.plan_sha,
            '--minimum-remaining',str(minimum_remaining)],timeout=command_timeout)
        _require(result.returncode==0,'Continuous UART reader is unavailable')
        proof=_record(result.stdout)
        _require(proof.get('kind')=='shiba-uart-live-v1' and proof.get('live') is True and
                 proof.get('plan_sha256')==self.plan_sha and
                 0<=self.clock()-proof['checked_monotonic']<=2.5 and
                 proof['deadline_monotonic']-self.clock()>=minimum_remaining,'UART proof expired in transit')
        anchor=self.runtime/'capture-anchor.json'
        if anchor.exists():
            _require(_record(read_private(anchor))==capture_identity(proof),'Continuous UART reader/log was replaced')
        return proof

    def slice(self,start,*,minimum_remaining=0):
        # Wait only for a complete current prefix; never silently discard a
        # malformed producer or the tail of a possible stock-kernel banner.
        for unused in range(20):
            proof=self.capture(minimum_remaining)
            raw=read_slice(self.runtime/'uart',proof,start)
            if not raw or raw.endswith(b'\n'):return proof,raw
            time.sleep(.05)
        raise ValueError('UART prefix remained incomplete')

    def enter(self):
        serial,properties=self.android()
        battery=self.command(['adb','-s',serial,'shell','-T','dumpsys','battery'])
        _require(battery.returncode==0,'Battery observation failed')
        values={}
        for key in ('level','temperature'):
            matches=re.findall(rb'^\s*'+key.encode()+rb': ([0-9]+)\s*$',battery.stdout,re.M)
            _require(len(matches)==1,'Ambiguous battery observation');values[key]=int(matches[0])
        _require(values['level']>=50 and values['temperature']<400,'Battery/temperature entry gate failed')
        private_json(self.runtime/'capture-anchor.json',capture_identity(self.capture(4000)))
        try:
            result=self.command(['adb','-s',serial,'reboot','bootloader'])
        except subprocess.TimeoutExpired:
            transport={'acknowledged':False,'failure':'timeout'}
        else:
            transport={'acknowledged':result.returncode==0,'exit':result.returncode}
        private_json(self.runtime/'entry-transport.json',transport)
        observation={'android_b_verified':True,'stage81_final_verified':True,
            'properties':properties,'battery':values,'entry_acknowledged':transport['acknowledged']}
        if not transport['acknowledged']:
            # The single ADB request can apply before its transport times out.
            # USB enumeration can settle later. Observe absence briefly; every
            # present endpoint must still pass the unchanged full capability gate.
            self.firmware=None
            deadline=self.clock()+30
            def entry_command(argv,timeout,**kwargs):
                remaining=deadline-self.clock()
                _require(remaining>0,'Entry observation window expired')
                return self.command(argv,timeout=min(timeout,remaining),**kwargs)
            for unused in range(61):
                if self.clock()>=deadline:break
                if unique_fastboot(self.plan['target_binding'],entry_command,allow_absent=True) is not None:
                    self.firmware=FastbootSession.probe(self.plan['target_binding'],ANDROID['ro.boot.bootloader'],
                        runner=entry_command,clock=self.clock)
                    break
                remaining=deadline-self.clock()
                if remaining>0:self.sleep(min(.5,remaining))
            _require(self.firmware is not None,'No bound Fastboot endpoint within entry observation window')
            _require(self.firmware.serial==serial,'Entry endpoint changed')
            remaining=deadline-self.clock()
            _require(remaining>0,'Entry observation window expired')
            self.capture(4000,command_timeout=min(5,remaining))
            _require(self.clock()<=deadline,'Entry observation window expired')
            observation.update(physical_fastboot_verified=True,endpoint=self.firmware.endpoint)
        return observation

    def endpoint(self):
        self.firmware=FastbootSession.probe(self.plan['target_binding'],ANDROID['ro.boot.bootloader'],
            runner=self.command,clock=self.clock)
        return self.firmware.endpoint

    def prepare_boot(self,action):
        _require(action in BOOT_PROFILES and self.firmware is not None,'Missing bootloader/role proof')
        if os.path.lexists(self.runtime/(action+'.json')):
            raise FileExistsError('Boot context is already reserved; no repeated firmware queries')
        budgets={'gate-boot':3600,'filesystem-boot':2400,'restore-boot':1200,'rescue-boot':650}
        before=self.capture(budgets[action])['end_offset']
        status=self.command(['fastboot','-s',self.firmware.serial,'oem','uart'])
        mux=self.command(['fastboot','-s',self.firmware.serial,'oem','uart','mux'])
        status_text=_output(status).replace('\r\n','\n');mux_text=_output(mux).replace('\r\n','\n')
        _require(re.findall(r'^\(bootloader\) (enabled|disabled)$',status_text,re.M)==['enabled'] and
                 re.findall(r'\b(?:enabled|disabled)\b',status_text,re.I)==['enabled'] and
                 re.findall(r'^\(bootloader\) \[\*\] ([A-Za-z0-9_-]+)$',mux_text,re.M)==['apc'] and
                 len(re.findall(r'\[\s*\*\s*\]',mux_text))==1,
                 'Existing APC UART selection is not enabled')
        deadline=self.clock()+5;record=None
        for unused in range(20):
            proof,raw=self.slice(before,minimum_remaining=budgets[action])
            _require(self.clock()<=deadline,'Query correlation deadline expired')
            record=uart_mux_record(raw)
            if record is not None:break
            time.sleep(.1)
        _require(record is not None,'No complete correlated UART query')
        nonce=os.urandom(32).hex()
        context={'action':action,'role':BOOT_PROFILES[action],'boot_nonce':nonce,
            'start_offset':proof['end_offset'],'monotonic':self.clock(),'capture_identity':capture_identity(proof),
            'wire_query_sha256':hashlib.sha256(record).hexdigest()}
        private_json(self.runtime/(action+'.json'),context)
        return nonce

    def boot(self,action,role):
        context=_record(read_private(self.runtime/(action+'.json')))
        _require(context['role']==role and self.journal.context(action)['boot_nonce']==context['boot_nonce'],
                 'RAM boot context does not match consumed intent')
        _require(self.clock()-context['monotonic']<=15,'RAM boot context expired')
        self.capture(600)
        result=self.firmware.ram_boot(role,self.plan['images'][role])
        return {'exit':result.returncode}

    def interval(self):
        try:
            context=_record(read_private(self.runtime/'gate-boot.json'))
            proof,raw=self.slice(context['start_offset'])
            _require(capture_identity(proof)==context['capture_identity'],'Original-gate capture identity changed')
            attempted=[BOOT_PROFILES[action] for action in BOOT_PROFILES if self.journal.consumed(action)]
            kernel_sequence(raw,attempted)
            return {'closed':True,'unexpected_android':False,'capture_gap':False}
        except (ValueError,OSError,KeyError):
            return {'closed':False,'unexpected_android':False,'capture_gap':True}

    def flash(self):
        _require(self.firmware is not None,'No qualified firmware endpoint')
        result=self.firmware.restore_original(self.plan['originals'][0])
        return {'exit':result.returncode}

    def return_entry(self):return {'physical_fastboot_verified':True}
    def return_start(self):return {'physical_start_cued':True,'keep_jig_attached':True}

    def boot_uart(self,context):
        role=context['role'];_require(role in PROFILES,'Unknown UART boot profile')
        for unused in range(40):
            _require(self.clock()-context['monotonic']<550,'Boot observation window expired')
            proof,raw=self.slice(context['start_offset'])
            _require(capture_identity(proof)==context['capture_identity'],'Boot UART reader identity changed')
            profile=PROFILES[role]
            key=uart_host_key(raw,release=profile['release'],trial=profile['trial'],variant=profile['trial'])
            if key is not None:
                _require(len(re.findall(rb'Linux[\x00-\x20]*version',raw,re.I))==1,
                         'Extra or malformed kernel observed in this boot')
                return raw
            time.sleep(.25)
        raise ValueError('No fresh UART-pinned SSH key before connection deadline')

    @contextmanager
    def connect(self,action,boot):
        context=_record(read_private(self.runtime/(boot+'.json')))
        _require(context['boot_nonce']==self.journal.context(boot)['boot_nonce'],
                 'Connection boot context differs from consumed intent')
        uart=self.boot_uart(context);deadline=context['monotonic']+550
        _require(0<deadline-self.clock()<=550,'SSH boot deadline expired')
        folder=self.runtime/('network-'+action);folder.mkdir(mode=0o700);sync_directory(self.runtime)
        lease=self.lease_factory(folder,context['role'],context['boot_nonce'],uart,deadline,
                                 runner=self.command,clock=self.clock)
        completed=False
        try:
            with lease:
                yield Connection(self,lease,context,action)
            completed=True
        finally:
            # Durable worker observations may already exist when teardown fails.
            # Keep this independent receipt; never mistake them for host cleanup.
            private_json(folder/'network-events.json',lease.events)
            private_json(folder/'network-result.json',{'action':action,'role':context['role'],
                'boot_nonce':context['boot_nonce'],'closed':lease.closed,
                'cleanup_errors':list(lease.cleanup_errors),'completed':completed,
                'interface_identity':list(lease.identity) if lease.identity is not None else None})


class Connection:
    def __init__(self,io,lease,context,action,*,packet_loader=restore_packet):
        self.io=io;self.lease=lease;self.context=context;self.action=action;self.feed_remaining=None
        self.packet_loader=packet_loader
        self.feed_checked_monotonic=None

    def ssh(self,command,*,timeout=12,stdin=None,before_submit=None,tty=False):
        self.io.boot_uart(self.context)
        if before_submit is not None:before_submit()
        options={'tty':True} if tty else {}
        result=self.lease.ssh(command,timeout=timeout,stdin=stdin,before_submit=before_submit,**options)
        self.io.boot_uart(self.context)
        return result.stdout

    def cohort(self):
        checked=self.io.clock()
        raw=self.ssh(COHORT_QUERY)
        observation=parse_cohort(raw,self.io.boot_uart(self.context),self.context['role'],self.context['boot_nonce'])
        self.feed_remaining=observation['feed_remaining_centiseconds']
        self.feed_checked_monotonic=checked
        return observation['cohort']

    def pty(self):
        raw=self.ssh("set -eu; test -t 0; test -t 1; printf 'SHIBA_UFS_HOST_PTY_V1\\n'; "
                     "/bin/busybox tty; printf 'SHIBA_UFS_HOST_PTY_END\\n'",tty=True)
        _require(type(raw) is bytes and len(raw)<=1024,'Oversized PTY response')
        lines=raw.replace(b'\r\n',b'\n').splitlines()
        _require(len(lines)==3 and lines[0]==b'SHIBA_UFS_HOST_PTY_V1' and
                 lines[-1]==b'SHIBA_UFS_HOST_PTY_END' and
                 re.fullmatch(rb'/dev/pts/(?:0|[1-9][0-9]{0,6})',lines[1]),'PTY response did not prove a terminal')
        return True

    def reopen_window(self):
        now=self.io.clock()
        _require(self.action=='restore-reopen' and self.context['role']=='restore' and
                 self.lease.deadline-now>=400 and type(self.feed_remaining) is int and
                 type(self.feed_checked_monotonic) in (int,float) and
                 0<=now-self.feed_checked_monotonic and
                 self.feed_remaining-100*(now-self.feed_checked_monotonic)>=40000,
                 'Insufficient reopen/restoration reserve')

    def reopen(self,checkpoint):
        from shiba_ufs_filesystem_host import _sha
        _require(_sha(checkpoint),'Malformed encrypted checkpoint')
        self.reopen_window()
        command=('set -u; export SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1 '
                 'SHIBA_UFS_REOPEN_CIPHERTEXT_SHA256='+checkpoint+'; '
                 '/bin/sh /libexec/ufs-reopen-worker.sh >/run/ufs-reopen-worker.log 2>&1; '
                 'rc=$?; set -e; printf "SHIBA_UFS_REOPEN_RESULT_V1\\nexit=%s\\n" "$rc"; '
                 '/bin/busybox head -c 4097 /run/shiba-ufs-reopen/claim.json; '
                 '/bin/busybox head -c 4097 /run/shiba-ufs-reopen/result.json; '
                 'printf "SHIBA_UFS_REOPEN_RESULT_END\\n"')
        # No target-side timeout/kill/retry. A lost foreground response leaves
        # the phase consumed and requires firmware recovery, not an upload.
        raw=self.ssh(command,timeout=120,before_submit=self.reopen_window)
        result=parse_reopen_frame(raw,checkpoint)
        observed=self.ssh('/bin/sh -c '+shlex.quote(reopen_retirement_query(result['worker_pid'])),timeout=20)
        retired=parse_reopen_retirement(observed,result['worker_pid'],result['start_tick'])
        _require(retired,'Reopen worker/helpers have not retired')
        return {'result':result,'worker_retired':True,
                'cleanup_verified':result['cleanup_exit']==result['work_cleanup_exit']==0 and result['mapping_closed']==1}

    def readback(self,*,unused):
        _require(type(unused) is bool and self.context['role']=='restore' and
                 self.lease.deadline-self.io.clock()>=80,'Insufficient restore/readback window')
        script=Path(__file__).with_name('ufs-host-readback.sh').read_text()+'\nufs_host_readback '+('gate' if unused else 'after')+'\n'
        raw=self.ssh('/bin/busybox timeout -s KILL 60 /bin/sh -c '+shlex.quote(script),timeout=65)
        return parse_readback(raw,receiver_unused=unused)

    def upload(self,checkpoint):
        self.upload_window()
        with self.packet_loader(self.io.plan['originals'][0],checkpoint) as descriptor:
            self.ssh('export SHIBA_DEBUG_TRIAL=mainline-ufs-image-restore-v1; exec /bin/shiba-ufs-image-receive',
                     timeout=70,stdin=descriptor,before_submit=self.upload_window)
        return {'exit':0}

    def upload_window(self):
        now=self.io.clock()
        _require(self.action=='restore-upload' and self.context['role']=='restore' and
                 self.lease.deadline-now>=130 and type(self.feed_remaining) is int and
                 type(self.feed_checked_monotonic) in (int,float) and
                 0<=now-self.feed_checked_monotonic and
                 self.feed_remaining-100*(now-self.feed_checked_monotonic)>=13000,
                 'Insufficient bound original-upload window')

    def restore_report(self):
        _require(self.action=='restore-observe' and self.context['role']=='restore','Wrong restore observation phase')
        for unused in range(120):
            _require(self.lease.deadline-self.io.clock()>=100,'Restore observation/readback reserve expired')
            pid=worker_pid(self.io.boot_uart(self.context),'restore')
            if pid is not None:
                tail=self.ssh('if test -f /run/ufs-image-restore-worker.log; then '
                    '/bin/busybox tail -n 1 /run/ufs-image-restore-worker.log | /bin/busybox head -c 4097; fi')
                try:parse_restore_transaction(tail)
                except ValueError:pass  # Producer may still be writing SG_IO rows.
                else:
                    if parse_retirement(self.ssh(retirement_query(pid)),pid):
                        return self.ssh('/bin/busybox head -c 2097153 /run/ufs-image-restore-worker.log'),True
            time.sleep(1)
        raise ValueError('No terminal restore report and worker retirement within the observation budget')

    def filesystem(self):
        _require(self.action=='filesystem-observe' and self.context['role']=='filesystem','Wrong filesystem observation phase')
        for unused in range(120):
            raw=self.ssh('if test -f /run/shiba-ufs-filesystem/result.json; then '
                '/bin/busybox head -c 4097 /run/shiba-ufs-filesystem/result.json; fi')
            if raw:
                parse_filesystem_result(raw)
                return raw
            time.sleep(1)
        raise ValueError('No completed filesystem report within the observation budget')
