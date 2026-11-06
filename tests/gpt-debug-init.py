"""Actual GPT init and watchdog with explicit PID, UID, sysfs and syscall adapters.

No target binary, device, physical filesystem mount or network is accessed.
The host BusyBox runs the shell, helper processes and SSH wrapper for real;
Dropbear key generation and its final daemon are local fixture scripts.
"""
import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--busybox', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
entry = root / 'tools/gpt-debug-init.sh'
assert entry.is_file(), 'Missing dedicated GPT diagnostic init'
source = entry.read_text()
cases = ('success', 'assets-published', 'deadline', 'release-once', 'wrong-release', 'old-trial', 'wrong-mode',
         'nonroot', 'non-pid1', 'arguments', 'missing-keys', 'ram-failure', 'configfs-failure', 'rndis-failure',
         'uid-producer-failure', 'release-producer-failure', 'state-producer-failure',
         'rx-producer-failure', 'tx-producer-failure')
runtime_failures = {'state-producer-failure', 'rx-producer-failure', 'tx-producer-failure'}

for case in cases:
    with tempfile.TemporaryDirectory(prefix='shiba-gpt-init-', dir='/dev/shm') as tmp:
        p = Path(tmp)
        for path in ('dev', 'proc/self', 'proc/1/fd', 'sys/class/udc/11210000.usb',
                     'sys/class/net/usb0/statistics', 'sys/kernel/config/usb_gadget/shiba/functions/rndis.usb0',
                     'sys/class/watchdog/watchdog0/device/of_node', 'sys/bus/platform/drivers/s3c2410-wdt',
                     'run', 'etc/shiba', 'lib', 'libexec', 'helpers'):
            (p / path).mkdir(parents=True, exist_ok=True)
        (p / 'proc/self/stat').write_text(('2' if case == 'non-pid1' else '1') + ' (init) S 0\n')
        (p / 'proc/self/mountinfo').write_text('')
        (p / 'proc/uptime').write_text('20.00 0.00\n')
        (p / 'sys/class/udc/11210000.usb/state').write_text('configured\n')
        for name in ('rx_packets', 'tx_packets'):
            (p / 'sys/class/net/usb0/statistics' / name).write_text('1\n')
        gadget = p / 'sys/kernel/config/usb_gadget/shiba'
        (gadget / 'functions/rndis.usb0/ifname').write_text('usb0\n')
        if case == 'rndis-failure':
            (gadget / 'configs/c.1').mkdir(parents=True)
            (gadget / 'configs/c.1/MaxPower').mkdir()
        if case != 'missing-keys':
            (p / 'etc/shiba/authorized_keys').write_text('PUBLIC-TEST-FIXTURE\n')
        wdt = p / 'sys/class/watchdog/watchdog0'
        for name, value in {'identity': 'S3C2410 Watchdog', 'nowayout': '1', 'timeout': '60',
                            'timeleft': '60', 'state': 'active', 'dev': '1:3'}.items():
            (wdt / name).write_text(value + '\n')
        (wdt / 'device/of_node/compatible').write_bytes(b'google,zuma-wdt\0')
        (wdt / 'device/driver').symlink_to(p / 'sys/bus/platform/drivers/s3c2410-wdt')
        (p / 'dev/watchdog0').write_bytes(b'')
        (p / 'synthetic-originals.bin').write_bytes(bytes(45056))

        def adapt(text):
            return re.sub(r'(?<![\w}/])/(dev|proc|sys|run|etc|tmp|root)(?=/|\b)',
                          lambda match: str(p / match.group(1)), text)

        for name in ('ram-debug-runtime', 'gpt-debug-runtime', 'watchdog-runtime'):
            library = (root / 'tools' / (name + '.sh')).read_text()
            if name == 'watchdog-runtime':
                # Only the device file type check changes. All owner, admission,
                # deadline and feed functions execute with private kernel files.
                assert library.count('[ -c "$wdt_dev" ]') == 1
                library = library.replace('[ -c "$wdt_dev" ]', '[ -f "$wdt_dev" ]')
            (p / 'lib' / (name + '.sh')).write_text(adapt(library))

        sshd = adapt((root / 'tools/ram-debug-sshd.sh').read_text())
        sshd = sshd.replace('/bin/busybox', shlex.quote(str(args.busybox)))
        for name in ('dropbearkey', 'dropbear'):
            sshd = sshd.replace('/bin/' + name,
                                shlex.quote(str(args.busybox)) + ' sh ' + shlex.quote(str(p / 'helpers' / (name + '.sh'))))
        (p / 'libexec/ram-debug-sshd.sh').write_text(sshd)
        helper_prefix = '\n'.join(f'{key}={shlex.quote(str(value))}' for key, value in {
            'native_bb': args.busybox, 'record': p / 'events', 'fixture': p,
        }.items()) + '\n'
        (p / 'helpers/fdcheck.sh').write_text(helper_prefix + r'''
if [ -L /proc/self/fd/3 ]; then state=leak; else state=closed; fi
printf 'fd3.%s role=%s\n' "$state" "$1" >>"$record"
''')
        (p / 'helpers/dropbearkey.sh').write_text(helper_prefix + r'''
"$native_bb" sh "$fixture/helpers/fdcheck.sh" ssh-key
if [ "$1" = -t ]; then
    printf 'keygen\n' >>"$record"
    printf 'synthetic-host-key\n' >"$fixture/run/ssh/hostkey"
else
    printf 'ssh-ed25519 PUBLIC-TEST-HOST-KEY\n'
fi
''')
        (p / 'helpers/dropbear.sh').write_text(helper_prefix + r'''
"$native_bb" sh "$fixture/helpers/fdcheck.sh" ssh-exec
printf 'ssh.exec %s\n' "$*" >>"$record"
''')
        for name in ('shiba-gpt-receive', 'shiba-ufs-gpt'):
            (p / 'helpers' / (name + '.sh')).write_text(helper_prefix +
                                                     f'printf "forbidden {name}\\n" >>"$record"\nexit 93\n')

        code = adapt(source)
        # Preserve the production bb wrapper and its fd redirection. Adapt
        # only its binary boundary, then handle OS operations in that adapter.
        code = code.replace('/bin/busybox "$@"', 'gpt_test_bb "$@"')
        for name in ('ram-debug-runtime', 'gpt-debug-runtime', 'watchdog-runtime'):
            code = code.replace('/lib/' + name + '.sh', str(p / 'lib' / (name + '.sh')))
        code = code.replace('/libexec/ram-debug-sshd.sh', str(p / 'libexec/ram-debug-sshd.sh'))
        code = code.replace('/bin/sh ', shlex.quote(str(args.busybox)) + ' sh ')
        for name in ('shiba-gpt-receive', 'shiba-ufs-gpt'):
            code = code.replace('/bin/' + name, shlex.quote(str(args.busybox)) +
                                ' sh ' + shlex.quote(str(p / 'helpers' / (name + '.sh'))))
        prefix = helper_prefix + f'scenario={shlex.quote(case)}\n'
        trial = 'mainline-ufs-image-restore-v1' if case == 'old-trial' else 'mainline-gpt-original-v1'
        mode = 'core_ufs1' if case == 'wrong-mode' else 'core_gpt1'
        prefix += f'export SHIBA_DEBUG_TRIAL={shlex.quote(trial)} SHIBA_DEBUG_WATCHDOG={shlex.quote(mode)}\n'
        if case == 'arguments':
            prefix += 'set -- forbidden\n'
        callbacks = r'''
cycles=0
gpt_test_bb() {
    "$native_bb" sh "$fixture/helpers/fdcheck.sh" helper
    for arg in "$@"; do
        case "$arg" in
            "$fixture"/*|/bin/busybox) ;;
            /dev|/dev/*|/proc|/proc/*|/sys|/sys/*|/run|/run/*|/etc|/etc/*|/tmp|/tmp/*|/root|/root/*) return 99 ;;
        esac
    done
    case "$1" in
        id)
            [ "$scenario" = nonroot ] && echo 1000 || echo 0
            if [ "$scenario" = uid-producer-failure ]; then
                printf 'producer.failed kind=uid status=37\n' >>"$record"
                return 37
            fi
            return 0
            ;;
        uname)
            printf 'uname.called\n' >>"$record"
            if [ "$scenario" = release-once ] && [ -f "$fixture/uname.used" ]; then
                printf 'unexpected-second-release\n'
                return 37
            fi
            : >"$fixture/uname.used"
            [ "$scenario" = wrong-release ] && echo wrong || echo 7.3.0-rc7-shiba-gpt-original1
            if [ "$scenario" = release-producer-failure ]; then
                printf 'producer.failed kind=release status=37\n' >>"$record"
                return 37
            fi
            return 0
            ;;
        stat)
            if [ "$2:$3" = '-c:%u:%a' ]; then
                value=$("$native_bb" "$@") || return
                printf '0:%s\n' "${value#*:}"
            elif [ "$2:$3" = '-c:%t:%T' ]; then
                [ "$4" = "$fixture/dev/watchdog0" ] || return 94
                echo 1:3
            else "$native_bb" "$@"; fi
            ;;
        cat)
            "$native_bb" "$@" || return
            case "$scenario:$2" in
                state-producer-failure:"$fixture/sys/class/udc/11210000.usb/state"|rx-producer-failure:"$fixture/sys/class/net/usb0/statistics/rx_packets"|tx-producer-failure:"$fixture/sys/class/net/usb0/statistics/tx_packets")
                    printf 'producer.failed kind=%s status=37\n' "${scenario%-producer-failure}" >>"$record"
                    return 37
                    ;;
            esac
            return 0
            ;;
        mount)
            printf 'mount %s\n' "$*" >>"$record"
            case "$*" in
                "mount -t devtmpfs devtmpfs $fixture/dev"|"mount -t proc proc $fixture/proc"|"mount -t sysfs sysfs $fixture/sys"|"mount -t devpts -o mode=620,ptmxmode=666 devpts $fixture/dev/pts") ;;
                "mount -t configfs configfs $fixture/sys/kernel/config") [ "$scenario" != configfs-failure ] ;;
                "mount -t tmpfs -o size=2m,mode=0700,nodev,nosuid,noexec tmpfs $fixture/run/shiba-gpt-original")
                    [ "$scenario" != ram-failure ] || return 37
                    printf '66 60 0:111 / %s rw,nodev,nosuid,noexec - tmpfs tmpfs rw,size=2048k,mode=700\n' \
                        "$fixture/run/shiba-gpt-original" >"$fixture/proc/self/mountinfo"
                    ;;
                *) return 95 ;;
            esac
            ;;
        ip) printf 'ip %s\n' "$*" >>"$record" ;;
        httpd)
            "$native_bb" sh "$fixture/helpers/fdcheck.sh" httpd
            printf 'httpd %s\n' "$*" >>"$record"
            ;;
        timeout)
            "$native_bb" sh "$fixture/helpers/fdcheck.sh" probe-helper
            printf 'probe %s\n' "$*" >>"$record"
            ;;
        sleep)
            cycles=$((cycles+1))
            if [ "$scenario:$cycles" = assets-published:1 ]; then
                [ ! -e "$fixture/run/shiba-gpt-original/originals.bin" ] &&
                    [ ! -e "$fixture/run/shiba-gpt-original/receive-once" ] || exit 96
                "$native_bb" cp "$fixture/synthetic-originals.bin" "$fixture/run/shiba-gpt-original/originals.bin"
                : >"$fixture/run/shiba-gpt-original/receive-once"
                "$native_bb" chmod 0400 "$fixture/run/shiba-gpt-original/originals.bin" "$fixture/run/shiba-gpt-original/receive-once"
                printf 'assets.published\n' >>"$record"
            fi
            if [ "$scenario" = deadline ]; then
                if [ "$cycles" -ge 4 ]; then wait; exit 0; fi
            else
                if [ "$cycles" -ge 3 ]; then wait; exit 0; fi
            fi
            case "$cycles:$scenario" in
                1:*) clock=25.00 ;;
                2:deadline) clock=919.99 ;;
                2:*) clock=30.00 ;;
                3:deadline) clock=920.00 ;;
            esac
            printf '%s 0.00\n' "$clock" >"$fixture/proc/uptime"
            ;;
        *) "$native_bb" "$@" ;;
    esac
}
emit() {
    case "$*" in
        SHIBA_DEBUG_HOST_PING*)
            if [ -L /proc/self/fd/3 ]; then fd_state=leak; else fd_state=closed; fi
            printf 'fd3.%s role=probe-shell\n' "$fd_state" >>"$record"
            ;;
    esac
    printf '%s\n' "$*" >>"$record"
}
'''
        anchor = 'if ! gpt_debug_main "$@"; then'
        assert code.count(anchor) == 1, 'Init test adapter entry moved'
        code = code.replace(anchor, callbacks + '\n' + anchor)
        r = subprocess.run([str(args.busybox), 'sh', '-c', prefix + code],
                           capture_output=True, text=True, timeout=10)
        assert r.returncode == 0, (case, r.returncode, r.stdout, r.stderr)
        events = (p / 'events').read_text().splitlines()
        opened = [line for line in events if line.startswith('SHIBA_WATCHDOG_OPEN ')]
        feeds = [line for line in events if line.startswith('SHIBA_WATCHDOG_FEED ')]
        good = case in ('success', 'assets-published', 'deadline', 'release-once')
        admitted = good or case in runtime_failures
        assert (len(opened) == 1) == admitted, (case, events, r.stderr)
        assert not any(line.startswith('fd3.leak ') for line in events), events
        assert not any(line.startswith('forbidden ') for line in events), events
        if case.endswith('-producer-failure'):
            kind = case[:-len('-producer-failure')]
            assert f'producer.failed kind={kind} status=37' in events, (case, events)
        if good:
            assert events.count('uname.called') == 1, (case, events)
            for role in ('helper', 'httpd', 'ssh-key', 'ssh-exec', 'probe-shell', 'probe-helper'):
                assert f'fd3.closed role={role}' in events, (role, events)
            assert len(feeds) == 3 and all('deadline_cs=92000' in line for line in opened), events
            assert (p / 'dev/watchdog0').read_bytes() == b'...', events
            assert (p / 'run/shiba-gpt-original').stat().st_mode & 0o777 == 0o700
            if case == 'assets-published':
                home = p / 'run/shiba-gpt-original'
                assert {path.name for path in home.iterdir()} == {'originals.bin', 'receive-once'}
                assert (home / 'originals.bin').read_bytes() == bytes(45056)
                assert (home / 'originals.bin').stat().st_mode & 0o777 == 0o400
                published = events.index('assets.published')
                assert len([line for line in events[published:] if line.startswith('SHIBA_WATCHDOG_FEED ')]) == 2, events
            else:
                assert not list((p / 'run/shiba-gpt-original').iterdir())
            assert (p / 'run/usb-proof/proof.txt').read_text() == (
                'SHIBA_RNDIS_PROOF trial=mainline-gpt-original-v1 release=7.3.0-rc7-shiba-gpt-original1\n')
            assert (p / 'root/.ssh/authorized_keys').read_text() == 'PUBLIC-TEST-FIXTURE\n'
            assert (p / 'run/ssh/hostkey').read_text() == 'synthetic-host-key\n'
            assert events.count('keygen') == 1
            assert any(line.startswith('ssh.exec -F -E -s -j -k -r ') and
                       line.endswith('-p 172.16.88.2:22') for line in events), events
            if case == 'deadline':
                assert len([line for line in events if line.startswith('SHIBA_WATCHDOG_STOP ') and
                            'reason=deadline' in line and 'feeds=3' in line]) == 1, events
                status = (p / 'run/watchdog/status').read_text()
                assert 'feeding=0\n' in status and 'deadline_cs=92000\n' in status and 'feeds=3\n' in status, status
            else:
                assert not any(line.startswith('SHIBA_WATCHDOG_STOP ') for line in events), events
            for path, value in {
                'idVendor': '0x1d6b', 'idProduct': '0x0104', 'bcdDevice': '0x0100', 'bcdUSB': '0x0200',
                'bDeviceClass': '0xef', 'bDeviceSubClass': '2', 'bDeviceProtocol': '1',
                'strings/0x409/serialnumber': 'shiba-gpt-original1',
                'strings/0x409/manufacturer': 'Mobile NixOS',
                'strings/0x409/product': 'Shiba RAM SSH diagnostic',
                'configs/c.1/strings/0x409/configuration': 'RNDIS', 'configs/c.1/MaxPower': '100',
                'functions/rndis.usb0/host_addr': '02:68:00:00:00:01',
                'functions/rndis.usb0/dev_addr': '02:68:00:00:00:02', 'UDC': '11210000.usb',
            }.items():
                assert (gadget / path).read_text() == value + '\n', path
            assert (gadget / 'configs/c.1/rndis.usb0').resolve() == gadget / 'functions/rndis.usb0'
            assert [line for line in events if line.startswith('ip ')] == [
                'ip ip link set lo up', 'ip ip link set usb0 up', 'ip ip addr add 172.16.88.2/30 dev usb0']
        elif case in runtime_failures:
            assert len(feeds) == 1, (case, events)
            assert (p / 'dev/watchdog0').read_bytes() == b'.', (case, events)
            assert not any(line.startswith('SHIBA_RNDIS_STATE ') for line in events), (case, events)
            assert not any(line.startswith('SHIBA_DEBUG_PROBE_STARTED ') for line in events), (case, events)
            assert any('SHIBA_GPT_INIT_ERROR' in line for line in events), (case, events)
            for role in ('helper', 'httpd', 'ssh-key', 'ssh-exec'):
                assert f'fd3.closed role={role}' in events, (case, role, events)
        else:
            assert not feeds, (case, events)
            assert any('SHIBA_GPT_INIT_ERROR' in line for line in events), (case, events)
            assert not any(line.startswith(('httpd ', 'ssh.exec ', 'keygen', 'forbidden ')) for line in events), (case, events)
            assert not (gadget / 'UDC').exists(), (case, events)

print(json.dumps({'cases': len(cases), 'actual_init_and_watchdog': True,
                  'actual_child_fd_checks': True,
                  'no_auto_start_after_assets': True, 'deadline_boundary_checked': True,
                  'scope': 'real host shell, files, child descriptors and SSH wrapper; UID/PID/sysfs/mount/network/watchdog device and Dropbear modeled'}))
