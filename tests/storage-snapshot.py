#!/usr/bin/env python3
"""Run the real capture shell on sparse regular files with identity modeled."""

from pathlib import Path
import hashlib
import copy
import json
import os
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
FIXTURE = json.loads((ROOT / 'tests/fixtures/shiba-storage-256gb.json').read_text())


class SnapshotTests(unittest.TestCase):
    def test_report_rejects_changed_scope_and_malformed_fields(self):
        import shiba_storage_snapshot as capture
        report = {'kind': 'shiba-storage-snapshot-v1', 'worker_pid': 123,
                  'start_tick': '456', 'inventory_sha256': 'a' * 64,
                  'files': {name: {'bytes': spec['bytes'], 'sha256': 'b' * 64}
                            for name, spec in capture.FILES.items()}}
        for field, value in [('worker_pid', True), ('worker_pid', 1), ('start_tick', '0'),
                             ('start_tick', str(2**64)), ('inventory_sha256', 'bad'), ('extra', True)]:
            with self.subTest(field=field, value=value):
                changed = dict(report, **{field: value})
                with self.assertRaises(ValueError):
                    capture.parse_report((json.dumps(changed) + '\n').encode())
        for changed_value in ({'bytes': True, 'sha256': 'b' * 64},
                              {'bytes': 20480, 'sha256': 'b' * 64},
                              {'bytes': 24576, 'sha256': 'c' * 64}):
            changed = copy.deepcopy(report)
            changed['files']['gpt-primary-1.bin'] = changed_value
            with self.assertRaises(ValueError):
                capture.parse_report((json.dumps(changed) + '\n').encode())

    def test_host_reserve_is_required_before_any_target_command(self):
        from shiba_storage_snapshot import collect_snapshot
        for field, value in [('deadline', 200), ('feed_remaining', 100),
                             ('feed_checked_monotonic', 101), ('action', 'restore-upload')]:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temporary:
                calls = []
                connection = SimpleNamespace(ssh=lambda *args, **kwargs: calls.append(args),
                    io=SimpleNamespace(clock=lambda: 100), context={'role': 'restore'}, action='gate-read',
                    lease=SimpleNamespace(deadline=550), feed_remaining=90000, feed_checked_monotonic=100)
                if field == 'deadline':
                    connection.lease.deadline = value
                else:
                    setattr(connection, field, value)
                with self.assertRaises(ValueError):
                    collect_snapshot(connection, FIXTURE['inventory'], FIXTURE['assessment'], Path(temporary))
                self.assertEqual(calls, [])

    def test_host_preserves_acquisition_before_gpt_qualification(self):
        import shiba_storage_snapshot as capture
        self.assertTrue(hasattr(capture, 'collect_snapshot'), 'Authenticated snapshot collection is missing')
        layout = runpy.run_path(str(ROOT / 'tests/storage-layout.py'))['LayoutTests']()
        layout.setUp()
        primary, backup = layout.synthetic_gpt_copies()
        for scenario in ('valid', 'unknown-pmbr', 'short-transfer', 'lost-response', 'worker-active'):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary:
                home = Path(temporary)
                if scenario == 'unknown-pmbr':
                    primary_bytes = bytes(24576)
                else:
                    primary_bytes = primary
                regions = {'primary': primary_bytes, 'backup': backup, 'misc': bytes(65536)}
                payloads = {name: regions[spec['region']] for name, spec in capture.FILES.items()}
                report = {'kind': 'shiba-storage-snapshot-v1', 'worker_pid': 123,
                          'start_tick': '456', 'inventory_sha256': hashlib.sha256(
                              capture.inventory_rows(FIXTURE['inventory'], FIXTURE['assessment'])).hexdigest(),
                          'files': {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                                    for name, data in payloads.items()}}
                calls = []
                def ssh(command, *, timeout, stdin=None, before_submit=None):
                    if before_submit is not None:
                        before_submit()
                    calls.append(command)
                    if command == '/bin/sh -s':
                        self.assertEqual(stdin.read(), capture.snapshot_script(
                            FIXTURE['inventory'], FIXTURE['assessment']))
                        if scenario == 'lost-response':
                            raise TimeoutError('Modeled response loss')
                        return (json.dumps(report) + '\n').encode()
                    if command.startswith('/bin/busybox cat /run/shiba-storage-snapshot/'):
                        name = command.rsplit('/', 1)[1]
                        data = payloads[name]
                        return data[:-1] if scenario == 'short-transfer' else data
                    self.assertIn('SHIBA_UFS_REOPEN_RETIRED_V1', command)
                    return ('SHIBA_UFS_REOPEN_RETIRED_V1\n7.3.0-rc7-shiba-ufs-restore1\nabsent\n'
                            f"active_helpers={1 if scenario == 'worker-active' else 0}\n"
                            'SHIBA_UFS_REOPEN_RETIRED_END\n').encode()
                connection = SimpleNamespace(ssh=ssh, io=SimpleNamespace(clock=lambda: 100),
                    context={'role': 'restore'}, action='gate-read',
                    lease=SimpleNamespace(deadline=550), feed_remaining=90000, feed_checked_monotonic=100)
                if scenario in ('short-transfer', 'lost-response', 'worker-active'):
                    with self.assertRaises((ValueError, TimeoutError)):
                        capture.collect_snapshot(connection, FIXTURE['inventory'], FIXTURE['assessment'], home)
                else:
                    result = capture.collect_snapshot(connection, FIXTURE['inventory'], FIXTURE['assessment'], home)
                    self.assertTrue(result['metadata_capture_verified'])
                    self.assertTrue(result['worker_retired'])
                    self.assertEqual(result['raw_gpt_verified'], scenario == 'valid')
                    for name, payload in payloads.items():
                        path = home / 'storage-snapshot' / name
                        self.assertEqual(path.read_bytes(), payload)
                        self.assertEqual(path.stat().st_mode & 0o777, 0o400)
                count = len(calls)
                with self.assertRaises(FileExistsError):
                    capture.collect_snapshot(connection, FIXTURE['inventory'], FIXTURE['assessment'], home)
                self.assertEqual(len(calls), count, 'A consumed capture repeated target traffic')
                self.assertEqual(calls.count('/bin/sh -s'), 1)
                if scenario == 'lost-response':
                    self.assertEqual(len(calls), 1)

    def test_target_exact_scoped_reads(self):
        self.run_target('valid', expected_reads=6, success=True)

    def test_refuses_geometry_or_receiver_changes_before_reading(self):
        for change in ('geometry', 'misc-name', 'receiver', 'preflight', 'short-primary', 'missing-size'):
            with self.subTest(change=change):
                reads = 6 if change == 'short-primary' else 0
                self.run_target(change, expected_reads=reads, success=False)

    def run_target(self, change, expected_reads, success):
        module = ROOT / 'tools/shiba_storage_snapshot.py'
        self.assertTrue(module.exists(), 'The bounded metadata capture implementation is missing')
        from shiba_storage_snapshot import snapshot_script, parse_report, FILES
        script = snapshot_script(FIXTURE['inventory'], FIXTURE['assessment'])
        with tempfile.TemporaryDirectory(prefix='shiba-metadata-', dir='/dev/shm') as temporary:
            home = Path(temporary)
            (home / 'run/ufs-image-restore').mkdir(parents=True)
            disk = home / 'lun-zero'
            primary = b'P' * 24576
            backup = b'B' * 20480
            with disk.open('xb') as stream:
                stream.truncate(499490816 * 512)
                stream.write(primary)
                stream.seek(62436347 * 4096)
                stream.write(backup)
            misc = home / 'misc'
            misc.write_bytes(b'M' * 65536)
            for block in FIXTURE['inventory']['blocks']:
                path = home / 'sys' / block['name']
                path.mkdir(parents=True)
                for field, value in [('ro', block['ro']), ('size', block['size512'])]:
                    (path / field).write_text(str(value) + '\n')
                if block['partname'] != '-':
                    (path / 'partition').write_text(block['name'][3:] + '\n')
                    (path / 'start').write_text(str(block['start512']) + '\n')
                    (path / 'uevent').write_text('PARTNAME=' + block['partname'] + '\n')
            if change == 'geometry':
                (home / 'sys/sda1/start').write_text('40\n')
            elif change == 'misc-name':
                (home / 'sys/sda3/uevent').write_text('PARTNAME=persist\n')
            elif change == 'receiver':
                (home / 'run/ufs-image-restore/receive-once').touch()
            elif change == 'missing-size':
                (home / 'sys/sda19/size').unlink()
            programs = {name: shutil.which(name) for name in
                        ('cat', 'dd', 'stat', 'mkdir', 'chmod', 'sha256sum', 'grep', 'cmp')}
            self.assertTrue(all(programs.values()))
            cli = home / 'cli.py'
            cli.write_text('''import json,subprocess,sys
from pathlib import Path
root=Path(ROOT); operation=sys.argv[1]; args=sys.argv[2:]
with (root/'operations.jsonl').open('a') as stream:
    stream.write(json.dumps([operation,*args])+'\\n')
if operation=='id': print('0')
elif operation=='uname': print('7.3.0-rc7-shiba-ufs-restore1')
elif operation=='stat' and '-f' in args: print('1021994')
elif operation=='stat' and '%t:%T' in args: print('8:3')
else:
    status=subprocess.run([PROGRAMS[operation],*args]).returncode
    if CHANGE=='short-primary' and operation=='dd':
        for arg in args:
            if arg.startswith('of=') and 'gpt-primary' in arg:
                with Path(arg[3:]).open('r+b') as stream: stream.truncate(20480)
    sys.exit(status)
'''.replace('ROOT', repr(str(home))).replace('PROGRAMS', repr(programs)).replace('CHANGE', repr(change)))
            preflight = home / 'preflight.py'
            preflight.write_text('import sys\n' + ('sys.exit(1)\n' if change == 'preflight' else '')
                                 + 'print(\'{"kind":"preflight","accepted":true}\')\n')
            adapted = script.decode().replace('/bin/busybox',
                shlex.quote(sys.executable) + ' ' + shlex.quote(str(cli)))
            adapted = adapted.replace('/bin/sh /libexec/ufs-image-restore-preflight.sh',
                shlex.quote(sys.executable) + ' ' + shlex.quote(str(preflight)))
            adapted = adapted.replace('/run/', str(home / 'run') + '/')
            adapted = adapted.replace('/sys/class/block/', str(home / 'sys') + '/')
            adapted = adapted.replace('/dev/sda3', str(misc)).replace('/dev/sda', str(disk))
            adapted = adapted.replace('test -b ', 'test -f ')
            result = subprocess.run(['/bin/sh', '-s'], input=adapted.encode(),
                                    capture_output=True, timeout=30)
            self.assertEqual(result.returncode == 0, success, result)
            if success:
                report = parse_report(result.stdout)
                self.assertEqual(set(report['files']), set(FILES))
                data = {'primary': primary, 'backup': backup, 'misc': misc.read_bytes()}
                for name, spec in FILES.items():
                    self.assertEqual(report['files'][name], {
                        'bytes': spec['bytes'], 'sha256': hashlib.sha256(data[spec['region']]).hexdigest()})
                    self.assertEqual((home / 'run/shiba-storage-snapshot' / name).read_bytes(),
                                     data[spec['region']])
            else:
                with self.assertRaises(ValueError):
                    parse_report(result.stdout)
            operations_path = home / 'operations.jsonl'
            operations = [json.loads(line) for line in operations_path.read_text().splitlines()]
            reads = [row for row in operations if row[0] == 'dd']
            self.assertEqual(len(reads), expected_reads)
            for row, (name, spec) in zip(reads, FILES.items()):
                expected_device = misc if spec['region'] == 'misc' else disk
                self.assertEqual(row[1:], [f'if={expected_device}',
                    f'of={home}/run/shiba-storage-snapshot/{name}', 'bs=4096',
                    f"skip={spec['skip']}", f"count={spec['bytes'] // 4096}", 'iflag=direct'])
            repeated = subprocess.run(['/bin/sh', '-s'], input=adapted.encode(),
                                      capture_output=True, timeout=10)
            self.assertNotEqual(repeated.returncode, 0)
            after = [json.loads(line) for line in (home / 'operations.jsonl').read_text().splitlines()]
            self.assertEqual(len([row for row in after if row[0] == 'dd']), expected_reads)


if __name__ == '__main__':
    unittest.main()
