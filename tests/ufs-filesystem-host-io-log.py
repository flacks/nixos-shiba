"""Validate source-shaped SG_IO transcripts; never submit a CDB or open a device."""
from pathlib import Path
import copy
import json
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import shiba_ufs_filesystem_host as host

assert hasattr(host, 'parse_restore_log'), 'Missing complete restore-log verifier'
original = host.ORIGINAL_SHA256
cipher = 'd' * 64
controls = []


def cdb(phase, index):
    if phase == 'restore-flush':
        return '35000000000000000000'
    opcode = 0x8a if phase == 'restore-write' else 0x88
    return (bytes([opcode, 0]) + (153478 + index * 16).to_bytes(8, 'big') +
            (16).to_bytes(4, 'big') + b'\0\0').hex()


def io(phase, index, **changes):
    return {'kind': 'sg-io', 'phase': phase, 'cdb': cdb(phase, index), 'ioctl_rc': 0,
            'errno': 0, 'status': 0, 'masked_status': 0, 'msg_status': 0,
            'host_status': 0, 'driver_status': 0, 'info': 0, 'residual': 0,
            'sense_bytes': 0, 'duration_ms': 1, 'sense': ''} | changes


def result(**changes):
    return {'kind': 'transaction', 'partition': 'boot_a', 'native_lba': 153478,
            'bytes': 67108864, 'chunk_bytes': 65536, 'original_verified': 1,
            'expected_status': 1, 'before_read_ok': 1, 'before_matches': 1,
            'persistence_proven': 1, 'write_commands': 1024, 'write_successes': 1024,
            'flush_ok': 1, 'after_read_ok': 1, 'after_matches': 1, 'restored': 1,
            'interrupted': 0, 'before_sha256': cipher, 'after_sha256': original,
            'accepted': True} | changes


before = [io('before-read', i) for i in range(1024)]
writes = [io('restore-write', i) for i in range(1024)]
flush = [io('restore-flush', 0)]
after = [io('after-read', i) for i in range(1024)]


def wire(records):
    return b''.join((json.dumps(row, separators=(',', ':')) + '\n').encode() for row in records)


def accept(label, records, final):
    assert host.parse_restore_log(wire(records + [final])) == final
    controls.append(label)


def refuse(label, records, final=None):
    try:
        host.parse_restore_log(wire(records + ([] if final is None else [final])))
    except ValueError:
        controls.append(label)
    else:
        raise AssertionError('Accepted bad log: ' + label)


full = before + writes + flush + after
accept('complete3073 commands and final transaction', full, result())
preflight = {'kind': 'preflight', 'accepted': True}
accept('actual worker adds two successful preflights before C output', [preflight, preflight] + full, result())
refuse('only one shell preflight', [preflight] + full, result())
refuse('extra shell preflight', [preflight] * 3 + full, result())
for row in ({'kind': 'preflight', 'accepted': False}, {'kind': 'preflight', 'accepted': 1},
            {'kind': 'preflight', 'accepted': True, 'extra': 0}, {'kind': 'other', 'accepted': True}):
    refuse('noncanonical shell preflight ' + str(row), [row, preflight] + full, result())
refuse('preflights cannot hide missing flush', [preflight, preflight] + before + writes + after, result())
refuse('preflights cannot replace I/O evidence', [preflight, preflight], result())
bad_prefixed = copy.deepcopy(full); bad_prefixed[1024]['host_status'] = 1
refuse('preflights cannot hide failed completion', [preflight, preflight] + bad_prefixed, result())
refusal = {'kind': 'transaction', 'phase': 'preflight', 'gate': 'cohort',
           'write_commands': 0, 'accepted': False}
assert host.parse_restore_log(wire([refusal])) == refusal
controls.append('native C preflight refusal has no data commands')
assert host.parse_restore_log(wire([preflight, preflight, refusal])) == refusal
controls.append('successful shell gates can precede C refusal without data commands')
for status in (0, -1):
    accept('missing/malformed optional checkpoint still restores ' + str(status), full,
           result(expected_status=status, before_matches=0, persistence_proven=0, accepted=False))
accept('failed before-read still restores', [io('before-read', 0, ioctl_rc=-1, errno=5)] + writes + flush + after,
       result(before_read_ok=0, before_matches=0, persistence_proven=0, before_sha256='0' * 64, accepted=False))
bad_writes = list(writes); bad_writes[7] = io('restore-write', 7, ioctl_rc=-1, errno=5)
accept('retired write error remains a failed restoration', before + bad_writes + flush + after,
       result(write_successes=1023, restored=0, accepted=False))
accept('failed flush remains failed despite matching after-read', before + writes + [io('restore-flush', 0, host_status=7)] + after,
       result(flush_ok=0, restored=0, accepted=False))
accept('after-read error cannot prove restoration', before + writes + flush + [io('after-read', 0, ioctl_rc=-1, errno=5)],
       result(after_read_ok=0, after_matches=0, after_sha256='0' * 64, restored=0, accepted=False))
accept('interruption can leave original restored without milestone', full, result(interrupted=1, accepted=False))
accept('interrupted before writes has only a before-read prefix', before[:4],
       result(before_read_ok=0, before_matches=0, persistence_proven=0, before_sha256='0' * 64,
              write_commands=0, write_successes=0, flush_ok=0, after_read_ok=0, after_matches=0,
              after_sha256='0' * 64, restored=0, interrupted=1, accepted=False))

refuse('successful transaction without I/O transcript', [], result())
refuse('I/O on preflight refusal', before[:1], refusal)
refuse('missing before-read', before[:-1] + writes + flush + after, result())
refuse('missing restore write', before + writes[:-1] + flush + after, result())
refuse('missing flush', before + writes + after, result())
refuse('duplicate flush', before + writes + flush + flush + after, result())
refuse('out-of-order phase', writes + before + flush + after, result())
refuse('duplicate transaction', full + [result()], result())
refuse('I/O after final transaction', full + [result(), io('after-read', 0)])
refuse('missing final transaction', full)
for key, value in [('cdb', cdb('restore-write', 1)), ('cdb', '35000000000000000000'),
                   ('cdb', cdb('restore-write', 0)[:2] + '08' + cdb('restore-write', 0)[4:]),
                   ('phase', 'other'), ('kind', 'command'), ('status', True), ('sense_bytes', 1),
                   ('sense', 'ff'), ('duration_ms', -1), ('extra', 0)]:
    records = copy.deepcopy(full); records[1024][key] = value
    refuse('bad command field ' + key + '=' + str(value), records, result())
for key in ('ioctl_rc', 'errno', 'status', 'masked_status', 'msg_status',
            'host_status', 'driver_status', 'info', 'residual'):
    records = copy.deepcopy(full); records[1024][key] = 1
    refuse('summary cannot hide failed completion ' + key, records, result())
records = copy.deepcopy(full); records[0]['ioctl_rc'] = -1; records[0]['errno'] = 5
refuse('read continues after retired command failure', records, result())
for raw in (wire(full + [result()]).rstrip(b'\n'), b'x' * (2 * 1024 * 1024 + 1)):
    try:
        host.parse_restore_log(raw)
    except ValueError:
        controls.append('incomplete/oversized transcript')
    else:
        raise AssertionError('Accepted unbounded transcript')
print(json.dumps({'controls_passed': len(controls), 'modeled_maximum_io_records': 3073,
                  'scope': 'source-shaped SG_IO JSONL contract only; no CDB submission, process or device'}))
