"""Bounded traffic test for the digest-bound Shiba RAM-only RNDIS trial."""
from pathlib import Path
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time

MAC = '02:67:00:00:00:01'
SERIAL = 'shiba-rndis67'

def find_interface(root=Path('/sys/class/net')):
    matches = []
    for iface in root.iterdir():
        try:
            if (iface/'address').read_text().strip().lower() != MAC:
                continue
            device = (iface/'device').resolve(strict=True)
            for parent in (device, *device.parents):
                if (parent/'idVendor').is_file():
                    if ((parent/'idVendor').read_text().strip() == '1d6b' and
                        (parent/'idProduct').read_text().strip() == '0104' and
                        (parent/'serial').read_text().strip() == SERIAL):
                        matches.append(iface)
                    break
        except (OSError, RuntimeError):
            # USB may vanish while recovering; never select partial identity.
            continue
    if len(matches) > 1:
        raise RuntimeError('Ambiguous Shiba RNDIS interface')
    return matches[0] if matches else None

def run(argv, timeout=10):
    return subprocess.run(['rtk','proxy',*argv], capture_output=True,
                          text=True, timeout=timeout)

def main():
    artifacts = Path(sys.argv[1]).resolve()
    result_path = artifacts/'host-traffic-result.json'
    assert not result_path.exists(), 'Preserve prior traffic attempt'
    manifest = json.loads((artifacts/'manifest.json').read_text())
    approval = json.loads((artifacts/'approval.json').read_text())
    assert approval['approved_by_owner'] and approval['candidate_sha256'] == manifest['candidate_sha256']
    assert hashlib.sha256((artifacts/'boot-mainline.img').read_bytes()).hexdigest() == manifest['candidate_sha256']
    # Reserve the one test before any command can change host interface state.
    fd=os.open(artifacts/'host-traffic-attempt.json',os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as stream:
        json.dump(dict(pid=os.getpid(),candidate_sha256=manifest['candidate_sha256'],
                       utc=datetime.datetime.now(datetime.timezone.utc).isoformat()),stream)
        stream.write('\n')
    result = dict(started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  candidate_sha256=manifest['candidate_sha256'], accepted=False,
                  network_writes=[], pings=[], http=[], cleanup=[])
    iface = None
    added = raised = False
    identity = None
    try:
        waiting = time.monotonic()+120
        while not (artifacts/'boot-attempt.json').exists():
            if time.monotonic() > waiting:
                raise RuntimeError('No boot attempt before host-test timeout')
            time.sleep(0.1)
        boot = json.loads((artifacts/'boot-attempt.json').read_text())
        assert boot['candidate_sha256'] == manifest['candidate_sha256']
        deadline = boot['host_monotonic']+75
        def forward(argv, timeout=10):
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise RuntimeError('Host traffic deadline reached before command')
            r=run(argv,timeout=min(timeout,remaining))
            if time.monotonic()>=deadline:
                raise RuntimeError('Host traffic deadline reached during command')
            return r
        while time.monotonic() < deadline:
            iface = find_interface()
            if iface:
                break
            time.sleep(0.15)
        if not iface:
            raise RuntimeError('No identified RNDIS interface within boot window')
        index = int((iface/'ifindex').read_text())
        identity = (iface.name, index, str((iface/'device').resolve()))
        result['interface'] = dict(name=iface.name, ifindex=index, device=identity[2], host_mac=MAC, usb_serial=SERIAL)
        def still_same():
            selected = find_interface()
            return (selected == iface and int((iface/'ifindex').read_text()) == index and
                    str((iface/'device').resolve()) == identity[2])
        def mutate(args):
            if not still_same():
                raise RuntimeError('RNDIS interface identity changed before host mutation')
            r = forward(['sudo','-n','ip',*args])
            result['network_writes'].append(dict(argv=['ip',*args], exit=r.returncode, stderr=r.stderr))
            if r.returncode:
                raise RuntimeError('Temporary host interface setup failed')
        r = forward(['ip','-j','address','show','dev',iface.name])
        assert r.returncode == 0
        before = json.loads(r.stdout)
        assert len(before) == 1 and before[0]['ifindex'] == index
        assert not any(x['family'] == 'inet' for x in before[0]['addr_info']), 'Unexpected pre-existing IPv4 address'
        result['before'] = before
        if 'UP' not in before[0]['flags']:
            # An ip command can apply before a timeout/error is reported.
            raised = True
            mutate(['link','set','dev',iface.name,'up'])
        added = True
        mutate(['address','add','172.16.88.1/30','dev',iface.name])
        expected = 'SHIBA_RNDIS_PROOF trial='+manifest['trial']+' release='+manifest['kernel_release']+'\n'
        while time.monotonic() < deadline:
            if not still_same():
                raise RuntimeError('RNDIS interface disappeared during traffic test')
            ping = forward(['ping','-n','-I',iface.name,'-c','3','-W','1','172.16.88.2'], timeout=8)
            result['pings'].append(dict(exit=ping.returncode, stdout=ping.stdout, stderr=ping.stderr))
            http = forward(['curl','--silent','--show-error','--fail','--noproxy','*',
                        '--interface','172.16.88.1','--max-time','3',
                        'http://172.16.88.2:8080/proof.txt'], timeout=5)
            result['http'].append(dict(exit=http.returncode, stdout=http.stdout, stderr=http.stderr))
            complete_ping = bool(re.search(r'3 packets transmitted, 3 (?:packets )?received', ping.stdout))
            if ping.returncode == 0 and complete_ping and http.returncode == 0 and http.stdout == expected:
                result.update(accepted=True, proof_sha256=hashlib.sha256(http.stdout.encode()).hexdigest(),
                              proof_body=http.stdout, traffic='Three ICMP exchanges plus exact TCP/HTTP proof response')
                break
            time.sleep(0.5)
    except Exception as exc:
        result['error'] = str(exc)
    finally:
        # Revert only this newly identified interface and our own temporary state.
        try:
            if identity and still_same():
                if added:
                    r=run(['sudo','-n','ip','address','del','172.16.88.1/30','dev',iface.name])
                    result['cleanup'].append(dict(action='remove-address', exit=r.returncode, stderr=r.stderr))
                if raised and still_same():
                    r=run(['sudo','-n','ip','link','set','dev',iface.name,'down'])
                    result['cleanup'].append(dict(action='restore-down', exit=r.returncode, stderr=r.stderr))
            elif identity:
                result['cleanup'].append(dict(action='USB interface gone; no cleanup mutation'))
        except Exception as exc:
            result['cleanup_error'] = str(exc)
        result['completed_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        fd=os.open(result_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as stream:
            json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps({k:result[k] for k in ['accepted','completed_utc']}))
    return 0 if result['accepted'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
