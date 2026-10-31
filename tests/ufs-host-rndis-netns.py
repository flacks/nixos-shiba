"""Actual ip/route/cleanup in an isolated netns; USB metadata and SSH modeled."""
from pathlib import Path
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shiba_ufs_backup import run


def isolated(parent_namespace):
    # This check precedes every network command. Both veth ends remain here;
    # there is no default route, host link, physical USB or external SSH peer.
    assert os.readlink('/proc/self/ns/net') != parent_namespace
    assert os.getuid() == 0
    import shiba_ufs_rndis as transport
    from shiba_ufs_observe import PROFILES
    from shiba_watchdog_host import find_interface
    ip = shutil.which('ip')
    assert ip
    def ip_call(arguments):
        response=run([ip,*arguments],timeout=5)
        assert response.returncode==0,(arguments,response.stderr)
        return response
    blob=b'\0\0\0\x0bssh-ed25519\0\0\0\x20'+b'x'*32
    key='ssh-ed25519 '+base64.b64encode(blob).decode()
    profile=PROFILES['restore']
    uart=('Linux version '+profile['release']+' fixture\nSHIBA_MAINLINE_VARIANT variant='+profile['trial']+'\n'+
          'SHIBA_MAINLINE_INIT_REACHED trial='+profile['trial']+' release='+profile['release']+'\n'+
          'SHIBA_DEBUG_SSH_HOST_KEY trial='+profile['trial']+' key='+key+'\n').encode()
    records=[]
    with tempfile.TemporaryDirectory(prefix='shiba-netns-',dir='/dev/shm') as temporary:
        fixture_home=Path(temporary)
        for kind in ('success','applied-timeout','expired-after-ssh'):
            ip_call(['link','add','shibahost','type','veth','peer','name','shibapeer'])
            try:
                ip_call(['link','set','dev','shibapeer','up'])
                before=json.loads(ip_call(['-j','address','show','dev','shibahost']).stdout)[0]
                assert 'UP' not in before['flags'] and not before['addr_info']
                folder=fixture_home/kind;folder.mkdir(mode=0o700)
                net=folder/'net';net.mkdir()
                interface=net/'shibahost';interface.mkdir()
                usb=folder/'usb';usb.mkdir();(usb/'interface').mkdir()
                for name,value in {'idVendor':'1d6b','idProduct':'0104','serial':'shiba-ufs-restore1'}.items():
                    (usb/name).write_text(value+'\n')
                (interface/'device').symlink_to(usb/'interface')
                (interface/'ifindex').write_text(str(before['ifindex'])+'\n')
                (interface/'address').write_text('02:68:00:00:00:01\n')
                clock=[100.0];ssh=[]
                def runner(argv,timeout,**kwargs):
                    if argv[0]=='ssh':
                        ssh.append(argv)
                        if kind=='expired-after-ssh':clock[0]=951
                        return subprocess.CompletedProcess(argv,0,b'fixture-ssh-reply\n',b'')
                    assert argv[0]=='ip' or argv[:3]==['sudo','-n','ip']
                    # Inside the new userns we already own CAP_NET_ADMIN.
                    # The sudo elevation boundary is explicitly modeled.
                    actual=[ip,*(argv[3:] if argv[0]=='sudo' else argv[1:])]
                    response=run(actual,timeout=timeout,**kwargs)
                    if kind=='applied-timeout' and argv[:5]==['sudo','-n','ip','address','add']:
                        assert response.returncode==0
                        raise subprocess.TimeoutExpired(argv,timeout)
                    return response
                lease=transport.RNDISLease(folder,'restore','a'*64,uart,950,runner=runner,
                    identify=lambda **kwargs:find_interface(net,**kwargs),clock=lambda:clock[0])
                error=None
                try:
                    with lease:
                        assert lease.ssh('fixture-command').stdout==b'fixture-ssh-reply\n'
                except (ValueError,RuntimeError,subprocess.TimeoutExpired) as exception:
                    error=type(exception).__name__
                assert (error is None)==(kind=='success'),(kind,error,lease.events)
                after=json.loads(ip_call(['-j','address','show','dev','shibahost']).stdout)[0]
                assert after['ifindex']==before['ifindex'] and 'UP' not in after['flags']
                assert not any(address['family']=='inet' for address in after['addr_info'])
                assert not lease.cleanup_errors,(kind,lease.cleanup_errors)
                assert len(ssh)==(0 if kind=='applied-timeout' else 1)
                records.append({'case':kind,'interface_restored':True,'cleanup_verified':True})
            finally:
                ip_call(['link','del','dev','shibahost'])
    print(json.dumps({'cases':records,'scope':'real isolated-netns ip/link/address/route/cleanup; USB metadata, sudo elevation and SSH replies modeled; no host network or device'}))


if len(sys.argv)==3 and sys.argv[1]=='--isolated':
    isolated(sys.argv[2])
else:
    assert len(sys.argv)==1
    parent=os.readlink('/proc/self/ns/net')
    response=run(['unshare','-Urn','--',sys.executable,'-B',str(Path(__file__).resolve()),'--isolated',parent],timeout=45)
    assert response.returncode==0,response.stderr.decode(errors='replace')
    assert os.readlink('/proc/self/ns/net')==parent
    print(response.stdout.decode(),end='')
