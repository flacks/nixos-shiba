"""Validate the bounded UFS workers' reports without authorizing any I/O.

A valid report alone is not cohort authentication, command/process retirement,
or physical acceptance. Those belong to the separately bound host workflow.
"""
import json
import re
from contextlib import contextmanager
import fcntl
import hashlib
import os
import stat

ORIGINAL_SHA256 = '1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478'
FILESYSTEM_TRIAL = 'mainline-ufs-filesystem-v1'
ORIGINAL_BYTES = 67108864
IO_FIELDS = {
    'kind', 'phase', 'cdb', 'ioctl_rc', 'errno', 'status', 'masked_status', 'msg_status',
    'host_status', 'driver_status', 'info', 'residual', 'sense_bytes', 'duration_ms', 'sense',
}
IO_PHASES = ('before-read', 'restore-write', 'restore-flush', 'after-read')
FILESYSTEM_FIELDS = {
    'trial', 'preparation_exit', 'transaction_exit', 'cleanup_exit', 'format_attempted',
    'flush_exit', 'after_exit', 'ciphertext_sha256', 'restoration_required', 'accepted',
}
RESTORE_FIELDS = {
    'kind', 'partition', 'native_lba', 'bytes', 'chunk_bytes', 'original_verified',
    'expected_status', 'before_read_ok', 'before_matches', 'persistence_proven',
    'write_commands', 'write_successes', 'flush_ok', 'after_read_ok', 'after_matches',
    'restored', 'interrupted', 'before_sha256', 'after_sha256', 'accepted',
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'Repeated JSON field')
        result[key] = value
    return result


def _constant(value):
    raise ValueError('Nonfinite JSON number')


def _record(raw):
    _require(type(raw) is bytes and 2 <= len(raw) <= 4096, 'Invalid record type/length')
    _require(raw.endswith(b'\n') and raw.count(b'\n') == 1, 'Incomplete or multiple record frames')
    value = json.loads(raw.decode('ascii'), object_pairs_hook=_unique, parse_constant=_constant)
    _require(type(value) is dict, 'Record must be an object')
    return value


def _integer(value, minimum, maximum):
    _require(type(value) is int and minimum <= value <= maximum, 'Invalid integer field')


def _boolean(value):
    _require(type(value) is bool, 'Invalid boolean field')


def _sha(value):
    return type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def parse_filesystem_result(raw):
    value = _record(raw)
    _require(set(value) == FILESYSTEM_FIELDS, 'Filesystem record fields changed')
    _require(value['trial'] == FILESYSTEM_TRIAL, 'Wrong filesystem trial')
    for field in ('preparation_exit', 'cleanup_exit', 'format_attempted'):
        _integer(value[field], 0, 1)
    for field in ('transaction_exit', 'flush_exit'):
        _integer(value[field], -1, 255)
    _integer(value['after_exit'], -1, 1)
    for field in ('restoration_required', 'accepted'):
        _boolean(value[field])
    _require(value['restoration_required'] == bool(value['format_attempted']), 'Inconsistent restoration flag')
    checkpoint = value['ciphertext_sha256']
    _require(checkpoint == '' or _sha(checkpoint), 'Malformed ciphertext digest')
    if value['format_attempted']:
        _require(value['preparation_exit'] == 0, 'Format preceded preparation')
    if not value['format_attempted'] or value['cleanup_exit'] != 0:
        _require(value['flush_exit'] == -1 and value['after_exit'] == -1 and checkpoint == '',
                 'Checkpoint preceded format/cleanup')
    elif value['flush_exit'] == 0:
        _require(value['after_exit'] in (0, 1), 'Missing post-flush result')
    else:
        _require(value['flush_exit'] > 0 and value['after_exit'] == 1 and checkpoint == '',
                 'Digest followed failed flush')
    if value['after_exit'] == 0:
        _require(_sha(checkpoint), 'Missing successful ciphertext digest')
    accepted = value['format_attempted'] == 1 and all(value[field] == 0 for field in (
        'preparation_exit', 'transaction_exit', 'cleanup_exit', 'flush_exit', 'after_exit'))
    _require(value['accepted'] == accepted, 'Inconsistent filesystem acceptance')
    return value


def parse_restore_transaction(raw):
    value = _record(raw)
    _require(value.get('kind') == 'transaction', 'Wrong restore record kind')
    if 'phase' in value:
        _require(set(value) == {'kind', 'phase', 'gate', 'accepted', 'write_commands'}, 'Refusal fields changed')
        _require(value['phase'] == 'preflight' and type(value['gate']) is str and
                 re.fullmatch(r'[a-z][a-z0-9-]{0,63}', value['gate']), 'Invalid refusal gate')
        _boolean(value['accepted'])
        _integer(value['write_commands'], 0, 0)
        _require(value['accepted'] is False, 'Preflight refusal claims success')
        return value
    _require(set(value) == RESTORE_FIELDS, 'Restore record fields changed')
    _require(value['partition'] == 'boot_a', 'Wrong restore partition')
    for field, number in (('native_lba', 153478), ('bytes', 67108864), ('chunk_bytes', 65536)):
        _integer(value[field], number, number)
    for field in ('original_verified', 'before_read_ok', 'before_matches', 'persistence_proven',
                  'flush_ok', 'after_read_ok', 'after_matches', 'restored', 'interrupted'):
        _integer(value[field], 0, 1)
    _integer(value['expected_status'], -1, 1)
    _integer(value['write_commands'], 0, 1024)
    _require(value['write_commands'] in (0, 1024), 'Incomplete final restore stream')
    _integer(value['write_successes'], 0, value['write_commands'])
    _boolean(value['accepted'])
    _require(_sha(value['before_sha256']) and _sha(value['after_sha256']), 'Malformed raw-read digests')
    if value['before_read_ok'] == 0:
        _require(value['before_sha256'] == '0' * 64, 'Digest from failed before-read')
    if value['after_read_ok'] == 0:
        _require(value['after_sha256'] == '0' * 64, 'Digest from failed after-read')
    if value['write_commands'] or value['before_read_ok']:
        _require(value['original_verified'] == 1, 'I/O before original verification')
    if value['flush_ok'] or value['after_read_ok']:
        _require(value['write_commands'] == 1024, 'Post-write operation before complete stream')
    if value['before_matches']:
        _require(value['before_read_ok'] == 1 and value['expected_status'] == 1, 'Unverified optional checkpoint')
    _require(value['persistence_proven'] == value['before_matches'], 'Inconsistent persistence report')
    after_matches = value['after_read_ok'] == 1 and value['after_sha256'] == ORIGINAL_SHA256
    _require(value['after_matches'] == int(after_matches), 'Inconsistent original readback')
    restored = value['write_successes'] == 1024 and value['flush_ok'] == 1 and after_matches
    _require(value['restored'] == int(restored), 'Inconsistent restoration report')
    accepted = value['persistence_proven'] == 1 and restored and value['interrupted'] == 0
    _require(value['accepted'] == accepted, 'Inconsistent restore acceptance')
    return value


def _expected_cdb(phase, index):
    if phase == 'restore-flush':
        return '35000000000000000000'
    opcode = 0x8a if phase == 'restore-write' else 0x88
    return (bytes([opcode, 0]) + (153478 + index * 16).to_bytes(8, 'big') +
            (16).to_bytes(4, 'big') + b'\0\0').hex()


def _io_record(raw, counts):
    value = _record(raw)
    _require(set(value) == IO_FIELDS and value['kind'] == 'sg-io', 'SG_IO fields changed')
    _require(type(value['phase']) is str and value['phase'] in IO_PHASES, 'Unknown I/O phase')
    phase = value['phase']
    limit = 1 if phase == 'restore-flush' else 1024
    _require(counts[phase] < limit, 'Too many phase commands')
    _require(value['cdb'] == _expected_cdb(phase, counts[phase]), 'Unexpected CDB/extent/options')
    _integer(value['ioctl_rc'], -(2**31), 2**31-1)
    _integer(value['errno'], 0, 4095)
    for field in ('status', 'masked_status', 'msg_status', 'sense_bytes'):
        _integer(value[field], 0, 255)
    for field in ('host_status', 'driver_status'):
        _integer(value[field], 0, 65535)
    for field in ('info', 'duration_ms'):
        _integer(value[field], 0, 2**32-1)
    _integer(value['residual'], -(2**31), 2**31-1)
    length = min(value['sense_bytes'], 96) * 2
    _require(type(value['sense']) is str and len(value['sense']) == length and
             re.fullmatch(r'[0-9a-f]*', value['sense']) is not None, 'Malformed sense bytes')
    # Match the actual image_submit predicate, including its strict info/errno
    # checks. Duration is diagnostic and does not imply command retirement.
    ok = all(value[field] == 0 for field in (
        'ioctl_rc', 'errno', 'status', 'masked_status', 'msg_status', 'host_status',
        'driver_status', 'info', 'residual', 'sense_bytes'))
    return phase, ok


def parse_restore_log(raw):
    """Cross-check every bounded CDB/completion against the terminal summary."""
    _require(type(raw) is bytes and 2 <= len(raw) <= 2 * 1024 * 1024 and raw.endswith(b'\n'),
             'Incomplete or oversized restore log')
    # The C engine's preflight callback emits two shell success records before
    # the buffered CDB transcript is printed at transaction completion.
    # Admit only that exact envelope; never filter arbitrary non-CDB records.
    preflight = b'{"kind":"preflight","accepted":true}\n'
    if raw.startswith(preflight):
        _require(raw.startswith(preflight * 2), 'Incomplete shell preflight envelope')
        raw = raw[len(preflight) * 2:]
    lines = raw.splitlines(keepends=True)
    _require(1 <= len(lines) <= 3074, 'Unexpected restore log count')
    result = parse_restore_transaction(lines[-1])
    if 'phase' in result:
        _require(len(lines) == 1, 'I/O precedes preflight refusal')
        return result
    counts = dict.fromkeys(IO_PHASES, 0)
    successes = dict.fromkeys(IO_PHASES, 0)
    last_phase = -1
    failed_reads = set()
    for line in lines[:-1]:
        phase, ok = _io_record(line, counts)
        position = IO_PHASES.index(phase)
        _require(position >= last_phase, 'I/O phases reordered')
        _require(phase not in failed_reads, 'Read continued after command failure')
        last_phase = position
        counts[phase] += 1
        successes[phase] += int(ok)
        if not ok and phase in ('before-read', 'after-read'):
            failed_reads.add(phase)
    _require(counts['restore-write'] == result['write_commands'] and
             successes['restore-write'] == result['write_successes'], 'Write completion count disagrees')
    _require(counts['restore-flush'] == int(result['write_commands'] == 1024), 'Missing or unexpected flush')
    _require(successes['restore-flush'] == result['flush_ok'], 'Flush completion disagrees')
    if result['write_commands'] == 0:
        _require(counts['after-read'] == 0, 'After-read before restoration')
    for phase, field in (('before-read', 'before_read_ok'), ('after-read', 'after_read_ok')):
        if result[field]:
            _require(counts[phase] == 1024 and successes[phase] == 1024, 'Incomplete successful raw read')
    return result


def ciphertext_checkpoint(raw):
    """Optional evidence; malformed or unsuccessful evidence becomes absent."""
    try:
        value = parse_filesystem_result(raw)
    except ValueError:
        return None
    if value['format_attempted'] == 1 and all(value[field] == 0 for field in (
            'preparation_exit', 'cleanup_exit', 'flush_exit', 'after_exit')):
        return value['ciphertext_sha256']
    return None


def restore_header(checkpoint):
    """Never let bad optional evidence prevent a valid original's upload."""
    return (checkpoint.encode('ascii') if _sha(checkpoint) else b'-' * 64) + b'\n'


def reported_original_restored(raw):
    return parse_restore_transaction(raw).get('restored') == 1


def reported_filesystem_persistent(filesystem_raw, restore_raw):
    restored = parse_restore_transaction(restore_raw)
    try:
        filesystem = parse_filesystem_result(filesystem_raw)
    except ValueError:
        return False
    return (filesystem['accepted'] and restored['accepted'] and
            restored['before_sha256'] == filesystem['ciphertext_sha256'])


def _write_all(fd, data):
    remaining = memoryview(data)
    while remaining:
        count = os.write(fd, remaining)
        _require(count > 0, 'Short packet write')
        remaining = remaining[count:]


@contextmanager
def restore_packet(original_path, checkpoint=None, *, expected_sha256=ORIGINAL_SHA256):
    """Own one sealed anonymous 65-byte-header + 64 MiB-body input descriptor.

    The optional digest adapter supports public-file tests. Production callers
    retain the source-pinned default, and the target independently rehashes its
    mandatory original before publishing readiness. No transport is opened here.
    """
    with _sealed_file(original_path, ORIGINAL_BYTES, expected_sha256,
                      restore_header(checkpoint)) as packet:
        yield packet


@contextmanager
def sealed_asset(path, size, expected_sha256):
    """Own immutable verified image bytes for a child's /proc/self/fd argument."""
    with _sealed_file(path, size, expected_sha256, b'') as asset:
        yield asset


@contextmanager
def _sealed_file(path, size, expected_sha256, prefix):
    _integer(size, 1, ORIGINAL_BYTES)
    _require(_sha(expected_sha256), 'Invalid asset digest')
    # O_PATH inspects a pinned inode without opening a FIFO or device for data.
    # Only after proving it is the owned regular asset do we open that inode
    # through the kernel's /proc FD link, avoiding a pathname-swap race.
    metadata = os.open(path, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
    source = None
    packet = None
    try:
        initial = os.fstat(metadata)
        _require(stat.S_ISREG(initial.st_mode) and initial.st_size == size and
                 stat.S_IMODE(initial.st_mode) == 0o400 and initial.st_nlink == 1 and
                 initial.st_uid == os.getuid(), 'Asset metadata changed')
        source = os.open('/proc/self/fd/' + str(metadata), os.O_RDONLY | os.O_CLOEXEC)
        packet = os.memfd_create('shiba-ufs-restore', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        _write_all(packet, prefix)
        digest = hashlib.sha256()
        remaining = size
        while remaining:
            data = os.read(source, min(65536, remaining))
            _require(data, 'Short original')
            remaining -= len(data)
            digest.update(data)
            _write_all(packet, data)
        _require(os.read(source, 1) == b'', 'Oversized original')
        final = os.fstat(source)
        for field in ('st_dev', 'st_ino', 'st_uid', 'st_mode', 'st_nlink', 'st_size', 'st_mtime_ns'):
            _require(getattr(initial, field) == getattr(final, field), 'Original changed during copy')
        _require(digest.hexdigest() == expected_sha256, 'Original digest mismatch')
        _require(os.fstat(packet).st_size == size + len(prefix), 'Invalid packet length')
        seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
        fcntl.fcntl(packet, fcntl.F_ADD_SEALS, seals)
        _require(fcntl.fcntl(packet, fcntl.F_GET_SEALS) & seals == seals, 'Packet not sealed')
        os.lseek(packet, 0, os.SEEK_SET)
        yield packet
    finally:
        if source is not None:
            os.close(source)
        os.close(metadata)
        if packet is not None:
            os.close(packet)
