"""Identity-bound RNDIS/SSH transport with legacy stage78 defaults."""
from pathlib import Path
import base64
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from shiba_ufs_backup import run as process_run
from shiba_watchdog_observe import collect as collect_watchdog

MAC = '02:68:00:00:00:01'
SERIAL = 'shiba-ufs71'

def find_interface(root=Path('/sys/class/net'), *, serial=None):
    serial = SERIAL if serial is None else serial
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
                        (parent/'serial').read_text().strip() == serial):
                        matches.append(iface)
                    break
        except (OSError, RuntimeError):
            # USB may vanish while recovering; never select partial identity.
            continue
    if len(matches) > 1:
        raise RuntimeError('Ambiguous Shiba RNDIS interface')
    return matches[0] if matches else None

def run(argv, timeout=10):
    return process_run(argv, timeout=timeout, text=True)


def uart_host_key(raw, *, release='7.3.0-rc7-shiba-watchdog-observe1',
                  trial='mainline-ufs-read-only-71', variant='mainline-watchdog-core-78'):
    # Complete newline-framed mainline records only, before the next kernel.
    text = raw.decode(errors='replace')
    banners = list(re.finditer(r'^Linux version '+re.escape(release)+r'(?=\s|$)', text, re.M))
    if not banners:
        return None
    if len(banners) != 1:
        raise ValueError('Ambiguous mainline kernel instance')
    text = text[banners[0].start():]
    next_kernel = text.find('\nLinux version ')
    if next_kernel >= 0:
        text = text[:next_kernel + 1]
    if text[text.rfind('\n') + 1:]:
        return None
    lines = [line.removesuffix('\r') for line in text.split('\n')]
    init_record = 'SHIBA_MAINLINE_INIT_REACHED trial='+trial+' release='+release
    init_count = lines.count(init_record)
    if not init_count and 'SHIBA_MAINLINE_INIT_REACHED' not in text:
        return None
    if init_count != 1 or text.count('SHIBA_MAINLINE_INIT_REACHED') != 1:
        raise RuntimeError('Ambiguous or malformed UART init identity')
    variant_record = 'SHIBA_MAINLINE_VARIANT variant='+variant
    if lines.count(variant_record) != 1 or text.count('SHIBA_MAINLINE_VARIANT') != 1 or lines.index(variant_record) >= lines.index(init_record):
        raise ValueError('Missing, ambiguous or misordered variant')
    prefix = 'SHIBA_DEBUG_SSH_HOST_KEY trial='+trial+' key='
    keys = [line[len(prefix):] for line in lines if line.startswith(prefix)]
    if text.count('SHIBA_DEBUG_SSH_HOST_KEY') != len(keys):
        raise RuntimeError('Malformed UART host-key producer')
    if not keys:
        return None
    if len(keys) != 1:
        raise RuntimeError('Ambiguous UART host identity')
    if any(ord(c) < 32 or ord(c) > 126 for c in keys[0]):
        raise RuntimeError('Nonprintable UART host-key record')
    key_line = prefix + keys[0]
    init_line = init_record
    if lines.index(key_line) <= lines.index(init_line):
        raise RuntimeError('UART host key precedes init')
    fields = keys[0].split()
    if len(fields) < 2 or fields[0] != 'ssh-ed25519':
        raise RuntimeError('Unexpected UART host-key format')
    blob = base64.b64decode(fields[1], validate=True)
    if len(blob) != 51 or blob[:15] != b'\0\0\0\x0bssh-ed25519' or blob[15:19] != b'\0\0\0\x20':
        raise RuntimeError('Invalid UART Ed25519 host key')
    return ' '.join(fields[:2])

def ssh_command(artifacts, command, tty=False, *, alias='shiba-watchdog-core-78'):
    return ['ssh', '-F', '/dev/null', '-b', '172.16.88.1',
            '-o', 'ConnectTimeout=3', '-o', 'BatchMode=yes',
            '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'GlobalKnownHostsFile=/dev/null',
            '-o', 'UserKnownHostsFile=' + str(artifacts/'ssh-known_hosts'),
            '-o', 'HostKeyAlias='+alias, '-o', 'HostKeyAlgorithms=ssh-ed25519',
            '-o', 'ForwardAgent=no', '-o', 'ForwardX11=no', '-o', 'ClearAllForwardings=yes',
            '-o', 'UpdateHostKeys=no', '-i', str(Path.home() / '.ssh' / 'id_ed25519'),
            '-tt' if tty else '-T', 'root@172.16.88.2', command]

def main(*, profile=None, observer=None, observation_field='watchdog_observation'):
    custom_profile = profile is not None
    profile = dict(profile) if custom_profile else dict(
        trial='mainline-ufs-read-only-71', release='7.3.0-rc7-shiba-watchdog-observe1',
        variant='mainline-watchdog-core-78', serial=SERIAL, alias='shiba-watchdog-core-78')
    if set(profile) != {'trial','release','variant','serial','alias'} or any(
            not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_.+-]{1,96}',value)
            for value in profile.values()):
        raise ValueError('Invalid host profile')
    if observation_field not in {'watchdog_observation','ram_crypto_observation'}:
        raise ValueError('Invalid observation result field')
    observe = collect_watchdog if observer is None else observer
    def identify():
        return find_interface(serial=profile['serial']) if custom_profile else find_interface()
    artifacts = Path(sys.argv[1]).resolve()
    result_path = artifacts/'host-traffic-result.json'
    assert not result_path.exists(), 'Preserve prior traffic attempt'
    manifest = json.loads((artifacts/'manifest.json').read_text())
    if (manifest['trial'] != profile['trial'] or manifest['kernel_release'] != profile['release'] or
            manifest.get('variant',None if custom_profile else profile['variant']) != profile['variant']):
        raise ValueError('Host profile does not match image identity')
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
        deadline = boot['host_monotonic']+850
        def forward(argv, timeout=10, stdin=None):
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise RuntimeError('Host traffic deadline reached before command')
            r=process_run(argv, timeout=min(timeout,remaining), stdin=stdin, text=True)
            if time.monotonic()>=deadline:
                raise RuntimeError('Host traffic deadline reached during command')
            return r
        while time.monotonic() < deadline:
            iface = identify()
            if iface:
                break
            time.sleep(0.15)
        if not iface:
            raise RuntimeError('No identified RNDIS interface within boot window')
        index = int((iface/'ifindex').read_text())
        identity = (iface.name, index, str((iface/'device').resolve()))
        result['interface'] = dict(name=iface.name, ifindex=index, device=identity[2], host_mac=MAC, usb_serial=profile['serial'])
        def still_same():
            nonlocal iface
            selected = identify()
            if (selected is None or int((selected/'ifindex').read_text()) != index or
                    str((selected/'device').resolve()) != identity[2]):
                return False
            if selected != iface:
                result.setdefault('interface_renames', []).append(
                    dict(before=iface.name, after=selected.name, ifindex=index))
            iface = selected
            return True
        def mutate(args):
            previous_name = iface.name
            if not still_same():
                raise RuntimeError('RNDIS interface identity changed before host mutation')
            args = list(args)
            name_index = args.index('dev') + 1
            if args[name_index] != previous_name:
                raise RuntimeError('Host mutation does not name the identified interface')
            args[name_index] = iface.name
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
                result.update(traffic_accepted=True, proof_sha256=hashlib.sha256(http.stdout.encode()).hexdigest(),
                              proof_body=http.stdout, traffic='Three ICMP exchanges plus exact TCP/HTTP proof response')
                break
            time.sleep(0.5)
        if not result.get('traffic_accepted'):
            raise RuntimeError('No complete packet proof')
        key = None
        while time.monotonic() < deadline:
            key = uart_host_key((artifacts/'uart-screen.private.log').read_bytes(),
                                release=profile['release'],trial=profile['trial'],variant=profile['variant'])
            if key:
                break
            time.sleep(.1)
        if not key:
            raise RuntimeError('No independently captured mainline SSH host key')
        with (artifacts/'ssh-known_hosts').open('x') as stream:
            stream.write(profile['alias'] + ' ' + key + '\n')
        os.chmod(artifacts/'ssh-known_hosts', 0o600)
        result['uart_host_key'] = key
        result['ssh'] = []
        proof = 'SHIBA_SSH_PROOF trial='+profile['trial']+' release='+profile['release']+'\n'
        command = "printf 'SHIBA_SSH_PROOF trial="+profile['trial']+" release=%s\\n' \"$(uname -r)\""
        def make_ssh(command, tty=False):
            return ssh_command(artifacts,command,tty=tty,alias=profile['alias'])
        for attempt_index in range(3):
            if not still_same():
                raise RuntimeError('Interface identity changed before SSH')
            response = forward(make_ssh(command), timeout=6)
            result['ssh'].append(dict(kind='command', exit=response.returncode,
                                      stdout=response.stdout, stderr=response.stderr))
            if response.returncode != 0 or response.stdout != proof:
                raise RuntimeError('Authenticated SSH proof failed')
            if attempt_index < 2:
                # Observe the independent supervisor beyond the outbound ping.
                if time.monotonic() + 5 >= deadline:
                    raise RuntimeError('Insufficient remaining SSH observation window')
                time.sleep(5)
        diagnostics = forward(make_ssh(
            ('cat /proc/uptime && cat /proc/1/status && cat /run/host-ping.log && '
             'cat /run/ssh/server.log && cat /proc/partitions && cat /proc/mounts && '
             'for disk in /sys/block/sd*; do [ -d "$disk" ] || continue; '
             'printf "SHIBA_UFS_QUEUE name=%s\\n" "${disk##*/}"; '
             'cat "$disk/queue/logical_block_size" "$disk/queue/physical_block_size" '
             '"$disk/stat" || exit 1; done || exit 1; '
             'dmesg > /run/ufs-kernel.log || exit 1; '
             'grep -vi "Kernel command line:" /run/ufs-kernel.log | '
             'grep -Ei "ufs|pinctrl|regulat|supplier|probe|defer|failed|timeout" || true; '
             'for device in /sys/bus/platform/devices/*; do '
             'of_node=$(readlink "$device/of_node" || true); '
             'case "${device##*/}:$of_node" in *ufs*|*shiba*|*pinctrl*|*regulator*) '
             'printf "SHIBA_UFS_PLATFORM name=%s\\n" "${device##*/}"; '
             'printf "of_node=%s\\n" "$of_node"; '
             'if [ -f "$device/modalias" ]; then '
             'printf "modalias="; cat "$device/modalias" || exit 1; fi; '
             'readlink "$device/driver" || printf "driver=unbound\\n"; '
             'if [ -f "$device/waiting_for_supplier" ]; then '
             'printf "waiting_for_supplier="; cat "$device/waiting_for_supplier" || exit 1; fi;; '
             'esac; done')), timeout=6)
        result['ssh'].append(dict(kind='diagnostics', exit=diagnostics.returncode,
                                  stdout=diagnostics.stdout, stderr=diagnostics.stderr))
        if diagnostics.returncode != 0:
            raise RuntimeError('SSH process diagnostics unavailable')
        reader, writer = os.pipe()
        try:
            terminal = forward(make_ssh(
                'test -t 0 && printf SHIBA_PTY_PROOF', tty=True), timeout=6, stdin=reader)
        finally:
            os.close(reader)
            os.close(writer)
        result['ssh'].append(dict(kind='pty', exit=terminal.returncode,
                                  stdout=terminal.stdout, stderr=terminal.stderr))
        if terminal.returncode != 0 or terminal.stdout != 'SHIBA_PTY_PROOF':
            raise RuntimeError('Live-input SSH PTY proof failed')
        result[observation_field] = observe(artifacts,make_ssh,still_same,deadline)
        if not result[observation_field]['accepted']:
            raise RuntimeError('Host observation was not accepted')
        if not still_same():
            raise RuntimeError('USB identity changed before final PTY proof')
        reader, writer = os.pipe()
        try:
            terminal = forward(make_ssh(
                'test -t 0 && printf SHIBA_PTY_PROOF', tty=True), timeout=6, stdin=reader)
        finally:
            os.close(reader)
            os.close(writer)
        result['ssh'].append(dict(kind='final-pty', exit=terminal.returncode,
                                  stdout=terminal.stdout, stderr=terminal.stderr))
        if terminal.returncode != 0 or terminal.stdout != 'SHIBA_PTY_PROOF':
            raise RuntimeError('Sustained live-input SSH PTY proof failed')
        result['accepted'] = True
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
        if result.get('cleanup_error') or any(x.get('exit', 0) != 0 for x in result['cleanup']):
            result['accepted'] = False
        result['completed_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        fd=os.open(result_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as stream:
            json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps({k:result[k] for k in ['accepted','completed_utc']}))
    return 0 if result['accepted'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
