"""Fixed read-only metadata acquisition contracts; no device I/O on import."""

from pathlib import Path
import hashlib
import re
import shlex
import tempfile

from shiba_storage_layout import validate_geometry
from shiba_storage_gpt import GPTError, parse_copies
from shiba_ufs_filesystem_host import _require, _record, _sha, _integer
from shiba_ufs_live import private_bytes, private_json
from shiba_ufs_reopen import retirement_query, parse_retirement

FILES = {
    'gpt-primary-1.bin': {'region': 'primary', 'bytes': 24576, 'skip': 0},
    'gpt-primary-2.bin': {'region': 'primary', 'bytes': 24576, 'skip': 0},
    'gpt-backup-1.bin': {'region': 'backup', 'bytes': 20480, 'skip': 62436347},
    'gpt-backup-2.bin': {'region': 'backup', 'bytes': 20480, 'skip': 62436347},
    'misc-1.bin': {'region': 'misc', 'bytes': 65536, 'skip': 0},
    'misc-2.bin': {'region': 'misc', 'bytes': 65536, 'skip': 0},
}


def inventory_rows(inventory, assessment):
    blocks, unused = validate_geometry(inventory, assessment)
    by_name = {item['name']: item for item in blocks}
    _require(by_name['sda']['size512'] == 499490816
             and by_name['sda3'] == {'name': 'sda3', 'ro': 1, 'start512': 294960,
                                    'size512': 2048, 'partname': 'misc'},
             'The qualified GPT and misc extents changed')
    return ''.join(f"{item['name']} {item['ro']} {item['start512']} "
                   f"{item['size512']} {item['partname']}\n"
                   for item in sorted(blocks, key=lambda item: item['name'])).encode('ascii')


def snapshot_script(inventory, assessment):
    rows = inventory_rows(inventory, assessment)
    source = Path(__file__).with_name('storage-snapshot.sh').read_bytes()
    marker = b'@SHIBA_STORAGE_EXPECTED_BLOCKS@'
    _require(source.count(marker) == 1, 'Storage capture template changed')
    return source.replace(marker, rows.rstrip(b'\n'))


def parse_report(raw):
    _require(type(raw) is bytes and len(raw) <= 4096, 'Oversized metadata report')
    value = _record(raw)
    _require(set(value) == {'kind', 'worker_pid', 'start_tick', 'inventory_sha256', 'files'}
             and value['kind'] == 'shiba-storage-snapshot-v1', 'Storage report schema changed')
    _integer(value['worker_pid'], 2, 9999999)
    tick = value['start_tick']
    _require(type(tick) is str and re.fullmatch(r'[1-9][0-9]{0,19}', tick)
             and int(tick) < 2**64, 'Invalid capture worker start tick')
    _require(_sha(value['inventory_sha256']), 'Invalid inventory digest')
    _require(type(value['files']) is dict and set(value['files']) == set(FILES),
             'The six metadata snapshots are required')
    for name, spec in FILES.items():
        item = value['files'][name]
        _require(type(item) is dict and set(item) == {'bytes', 'sha256'}
                 and type(item['bytes']) is int and item['bytes'] == spec['bytes']
                 and _sha(item['sha256']), 'Invalid snapshot descriptor: ' + name)
    for region in ('primary', 'backup', 'misc'):
        pair = [value['files'][name] for name, spec in FILES.items() if spec['region'] == region]
        _require(pair[0] == pair[1], 'Repeated metadata reads disagree: ' + region)
    return value


def capture_window(connection):
    now = connection.io.clock()
    _require(connection.action == 'gate-read' and connection.context['role'] == 'restore'
             and connection.lease.deadline - now >= 180
             and type(connection.feed_remaining) is int
             and type(connection.feed_checked_monotonic) in (int, float)
             and 0 <= now - connection.feed_checked_monotonic
             and connection.feed_remaining - 100 * (now - connection.feed_checked_monotonic) >= 18000,
             'Insufficient authenticated metadata capture window')


def collect_snapshot(connection, inventory, assessment, runtime):
    """Acquire once, preserve privately, then qualify the bytes without repair."""
    rows = inventory_rows(inventory, assessment)
    script = snapshot_script(inventory, assessment)
    home = Path(runtime) / 'storage-snapshot'
    home.mkdir(mode=0o700)
    capture_window(connection)
    private_bytes(home / 'capture-script.sh', script)
    # stdin is a host file descriptor, never shell interpolation or an upload to
    # the restore receiver. A lost response consumes the enclosing gate intent.
    with tempfile.TemporaryFile() as source:
        source.write(script)
        source.seek(0)
        raw = connection.ssh('/bin/sh -s', timeout=90, stdin=source,
                             before_submit=lambda: capture_window(connection))
    private_bytes(home / 'capture-report.json', raw)
    report = parse_report(raw)
    _require(report['inventory_sha256'] == hashlib.sha256(rows).hexdigest(),
             'Fresh target inventory differs from the frozen geometry')
    raw = connection.ssh('/bin/sh -c ' + shlex.quote(retirement_query(report['worker_pid'])), timeout=30)
    private_bytes(home / 'retirement-frame.txt', raw)
    _require(parse_retirement(raw, report['worker_pid'], report['start_tick']),
             'Metadata capture worker or helpers have not retired')
    payloads = {}
    for name, spec in FILES.items():
        raw = connection.ssh('/bin/busybox cat /run/shiba-storage-snapshot/' + name, timeout=10)
        private_bytes(home / name, raw)
        _require(len(raw) == spec['bytes']
                 and hashlib.sha256(raw).hexdigest() == report['files'][name]['sha256'],
                 'Metadata transfer is incomplete or changed: ' + name)
        payloads[name] = raw
    for region in ('primary', 'backup', 'misc'):
        pair = [payloads[name] for name, spec in FILES.items() if spec['region'] == region]
        _require(pair[0] == pair[1], 'Transferred repeated reads disagree: ' + region)

    # Keep all six originals before format qualification. An unfamiliar firmware
    # PMBR/header remains useful evidence and is never normalized or repaired.
    gpt_verified = False
    try:
        gpt = parse_copies(payloads['gpt-primary-1.bin'], payloads['gpt-backup-1.bin'], 62436352)
        actual = {f"sda{item['number']}": (item['partname'], item['first_lba'] * 8,
                  (item['last_lba'] - item['first_lba'] + 1) * 8) for item in gpt['partitions']}
        expected = {item['name']: (item['partname'], item['start512'], item['size512'])
                    for item in inventory['blocks']
                    if item['name'].startswith('sda') and item['name'] != 'sda'}
        _require(actual == expected, 'Raw GPT differs from the captured Linux partition map')
        private_json(home / 'gpt-analysis.json', gpt)
        gpt_verified = True
    except (GPTError, ValueError) as error:
        private_json(home / 'gpt-analysis.json', {'qualified': False, 'reason': str(error)})
    result = {'metadata_capture_verified': True, 'raw_gpt_verified': gpt_verified,
              'worker_retired': True, 'receiver_unused': True,
              'metadata_read_bytes': sum(item['bytes'] for item in FILES.values()),
              'inventory_sha256': report['inventory_sha256'], 'files': report['files']}
    private_json(home / 'acquisition.json', result)
    return result
