"""Execute actual host main with modeled ip/curl boundaries; no host mutations."""
from pathlib import Path
import hashlib
import importlib.util
import json
from types import SimpleNamespace
import subprocess
import sys
import tempfile
import time

path=Path(__file__).parents[1]/'tools/shiba_rndis_host.py'
spec=importlib.util.spec_from_file_location('host',path)
host=importlib.util.module_from_spec(spec);spec.loader.exec_module(host)
with tempfile.TemporaryDirectory(prefix='shiba-rndis-host-main-') as tmp:
    root=Path(tmp)
    iface=root/'sys-net/usb-test';iface.mkdir(parents=True)
    device=root/'device';device.mkdir();(iface/'device').symlink_to(device)
    (iface/'ifindex').write_text('42\n')
    body=b'test image';digest=hashlib.sha256(body).hexdigest()
    def seed(name):
        a=root/name;a.mkdir()
        (a/'boot-mainline.img').write_bytes(body)
        (a/'manifest.json').write_text(json.dumps(dict(candidate_sha256=digest,trial='mainline-usb-rndis-67',kernel_release='7.3.0-rc7-shiba-rndis1')))
        (a/'approval.json').write_text(json.dumps(dict(approved_by_owner=True,candidate_sha256=digest)))
        (a/'boot-attempt.json').write_text(json.dumps(dict(candidate_sha256=digest,host_monotonic=time.monotonic())))
        return a
    host.find_interface=lambda:iface
    active=[];calls=[]
    def run(argv,timeout=10):
        calls.append(argv)
        if argv[:3]==['ip','-j','address']:
            return SimpleNamespace(returncode=0,stdout=json.dumps([dict(ifindex=42,flags=['UP'],addr_info=[])]),stderr='')
        if argv[:4]==['sudo','-n','ip','address']:
            if argv[4]=='add':
                active.append('172.16.88.1/30')
                raise subprocess.TimeoutExpired(argv,timeout)
            assert argv[4]=='del';active.clear()
            return SimpleNamespace(returncode=0,stdout='',stderr='')
        raise AssertionError('Unexpected modeled command '+repr(argv))
    host.run=run
    a=seed('applied-timeout');sys.argv=[str(path),str(a)]
    assert host.main()==1
    assert not active, 'applied host address survives command timeout'
    a=seed('existing-attempt');(a/'host-traffic-attempt.json').write_text('{}');calls.clear()
    sys.argv=[str(path),str(a)]
    try:
        host.main()
    except FileExistsError:
        pass
    else:
        raise AssertionError('existing host attempt was not reserved/rejected')
    assert not calls, 'duplicate attempt reached network boundary'
print('Actual host main: applied-error cleanup and exclusive attempt reservation pass; commands modeled')
