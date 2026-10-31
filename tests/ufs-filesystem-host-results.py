"""Host protocol controls using the real workers' documented record shapes.

Success/failure data is modeled; this never opens a device or transport.
The short restore cohort refusal matches the packed native C entry output.
"""
from pathlib import Path
import copy
import json
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import shiba_ufs_filesystem_host as host

controls = []
original = '1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478'
cipher = 'd' * 64


def wire(value):
    return (json.dumps(value, separators=(',', ':')) + '\n').encode()


def filesystem(**changes):
    value = {'trial': 'mainline-ufs-filesystem-v1', 'preparation_exit': 0,
             'transaction_exit': 0, 'cleanup_exit': 0, 'format_attempted': 1,
             'flush_exit': 0, 'after_exit': 0, 'ciphertext_sha256': cipher,
             'restoration_required': True, 'accepted': True}
    return value | changes


def restore(**changes):
    value = {'kind': 'transaction', 'partition': 'boot_a', 'native_lba': 153478,
             'bytes': 67108864, 'chunk_bytes': 65536, 'original_verified': 1,
             'expected_status': 1, 'before_read_ok': 1, 'before_matches': 1,
             'persistence_proven': 1, 'write_commands': 1024, 'write_successes': 1024,
             'flush_ok': 1, 'after_read_ok': 1, 'after_matches': 1, 'restored': 1,
             'interrupted': 0, 'before_sha256': cipher, 'after_sha256': original,
             'accepted': True}
    return value | changes


def refused(name, function, value):
    try:
        function(value)
    except ValueError:
        controls.append(name)
    else:
        raise AssertionError('Accepted invalid protocol: ' + name)


assert host.parse_filesystem_result(wire(filesystem())) == filesystem()
assert host.parse_restore_transaction(wire(restore())) == restore()
assert host.ciphertext_checkpoint(wire(filesystem())) == cipher
assert host.reported_original_restored(wire(restore()))
assert host.reported_filesystem_persistent(wire(filesystem()), wire(restore()))
controls.append('full reported success')

for status in (0, -1):
    value = restore(expected_status=status, before_matches=0, persistence_proven=0, accepted=False)
    assert host.reported_original_restored(wire(value))
    assert not host.reported_filesystem_persistent(wire(filesystem()), wire(value))
    controls.append('optional checkpoint absent/malformed ' + str(status))
value = restore(before_matches=0, persistence_proven=0, before_sha256='e' * 64, accepted=False)
assert host.reported_original_restored(wire(value))
assert not host.reported_filesystem_persistent(wire(filesystem()), wire(value))
controls.append('checkpoint mismatch cannot hide reported restoration')
value = restore(before_read_ok=0, before_matches=0, persistence_proven=0,
                before_sha256='0' * 64, accepted=False)
assert host.reported_original_restored(wire(value))
assert not host.reported_filesystem_persistent(wire(filesystem()), wire(value))
controls.append('before-read failure cannot hide reported restoration')
assert host.reported_original_restored(wire(restore(interrupted=1, accepted=False)))
assert not host.reported_filesystem_persistent(wire(filesystem()), wire(restore(interrupted=1, accepted=False)))
controls.append('interruption loses milestone even when original is restored')

for changes in ({'write_successes': 1023}, {'flush_ok': 0},
                {'after_read_ok': 0, 'after_matches': 0, 'after_sha256': '0' * 64}):
    value = restore(**changes, restored=0, accepted=False)
    assert host.parse_restore_transaction(wire(value)) == value
    assert not host.reported_original_restored(wire(value))
    controls.append('conservative failed completion ' + str(changes))

refusal = {'kind': 'transaction', 'phase': 'preflight', 'gate': 'cohort',
           'accepted': False, 'write_commands': 0}
assert host.parse_restore_transaction(wire(refusal)) == refusal
assert not host.reported_original_restored(wire(refusal))
assert not host.reported_filesystem_persistent(wire(filesystem()), wire(refusal))
controls.append('actual native C cohort-refusal shape')

failed = filesystem(transaction_exit=1, accepted=False)
assert host.ciphertext_checkpoint(wire(failed)) == cipher
assert not host.reported_filesystem_persistent(wire(failed), wire(restore()))
controls.append('failed filesystem can still supply a valid optional checkpoint')
not_formatted = filesystem(preparation_exit=1, transaction_exit=-1, format_attempted=0,
                          flush_exit=-1, after_exit=-1, ciphertext_sha256='',
                          restoration_required=False, accepted=False)
assert host.parse_filesystem_result(wire(not_formatted)) == not_formatted
assert host.ciphertext_checkpoint(wire(not_formatted)) is None
assert host.ciphertext_checkpoint(b'broken\n') is None
controls.append('no checkpoint before format or on broken optional record')

for value in (None, '', 'f' * 63, 'F' * 64, 'f' * 65, 'f' * 63 + '\n', b'f' * 64, 7):
    assert host.restore_header(value) == b'-' * 64 + b'\n'
    controls.append('bad optional checkpoint becomes missing header ' + repr(value))
assert host.restore_header(cipher) == cipher.encode() + b'\n'
controls.append('valid65-byte optional header')

for parser, good in ((host.parse_filesystem_result, filesystem()),
                     (host.parse_restore_transaction, restore())):
    for raw in (b'', wire(good).rstrip(b'\n'), wire(good) + b'\n', wire(good) + wire(good),
                b'x' * 4097 + b'\n', b'{"bad":"\xff"}\n', b'[]\n'):
        refused('framing ' + repr(raw[:24]), parser, raw)
    value = copy.deepcopy(good); value['extra'] = 1
    refused('extra field', parser, wire(value))
    value = copy.deepcopy(good); del value['accepted']
    refused('missing field', parser, wire(value))
    value = copy.deepcopy(good); value['accepted'] = 1
    refused('integer is not boolean accepted', parser, wire(value))
    duplicate = wire(good).replace(b'{', b'{"accepted":false,', 1)
    refused('duplicate field', parser, duplicate)
    refused('nonfinite JSON', parser, b'{"accepted":NaN}\n')

for key, value in [('trial', 'mainline-ufs-image-restore-v1'), ('format_attempted', True),
                   ('format_attempted', 2), ('preparation_exit', 0.0), ('transaction_exit', 256),
                   ('restoration_required', 1), ('restoration_required', False),
                   ('ciphertext_sha256', 'F' * 64), ('ciphertext_sha256', ''), ('accepted', False)]:
    refused('filesystem ' + key + '=' + repr(value), host.parse_filesystem_result, wire(filesystem(**{key: value})))

for key, value in [('partition', 'boot_b'), ('native_lba', 153479), ('native_lba', 153478.0),
                   ('bytes', 65536), ('chunk_bytes', 4096), ('original_verified', True),
                   ('original_verified', 0), ('expected_status', 2), ('expected_status', False),
                   ('before_read_ok', 0), ('before_matches', 0), ('persistence_proven', 0),
                   ('write_commands', 1023), ('write_successes', 1025), ('flush_ok', 0),
                   ('after_read_ok', 0), ('after_matches', 0), ('restored', 0),
                   ('interrupted', 1), ('after_sha256', cipher), ('after_sha256', 'F' * 64),
                   ('accepted', False)]:
    refused('restore ' + key + '=' + repr(value), host.parse_restore_transaction, wire(restore(**{key: value})))

assert not host.reported_filesystem_persistent(wire(filesystem()), wire(restore(before_sha256='e' * 64)))
controls.append('reported persistence must bind filesystem ciphertext')
print(json.dumps({'controls_passed': len(controls), 'scope': 'host validation over worker-shaped models and native-refusal shape; no device/transport execution'}))
