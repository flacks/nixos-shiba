"""Read-only host verification of the already-retired local prefix transaction."""
import hashlib
import json
import os
from pathlib import Path
import re
import time

TRIAL = 'mainline-ufs-bounded-write-73'
RELEASE = '7.3.0-rc7-shiba-ufs-prefix1'
FULL_SHA256 = '1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478'
PHASES = [('original-read', 0x88), ('pattern-write', 0x8a), ('pattern-flush', 0x35),
          ('pattern-read', 0x88), ('restore-write', 0x8a), ('restore-flush', 0x35), ('restore-read', 0x88)]


def require(value, message):
    if not value:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate receipt JSON key')
        result[key] = value
    return result


def integer(value, expected):
    return type(value) is int and value == expected


def parse_result(payload):
    if isinstance(payload, bytes):
        payload = payload.decode('utf-8', errors='strict')
    require(len(payload) <= 32768 and payload.endswith('\n'), 'Incomplete or oversized receipt')
    rows = [json.loads(line, object_pairs_hook=unique_object) for line in payload.split('\n')[:-1]]
    require(len(rows) == 9 and all(type(row) is dict for row in rows), 'Incomplete command sequence')
    worker, transaction = rows[0], rows[-1]
    require(worker.get('trial') == TRIAL and worker.get('accepted') is True, 'Worker did not accept transaction')
    for field in ('before_exit', 'transaction_exit', 'after_exit'):
        require(integer(worker.get(field), 0), 'Failed worker phase: ' + field)
    for row, (phase, opcode) in zip(rows[1:-1], PHASES, strict=True):
        expected = bytes([opcode]) + bytes(9) if opcode == 0x35 else (
            bytes([opcode, 0]) + (153478).to_bytes(8, 'big') + (16).to_bytes(4, 'big') + bytes(2))
        require(row.get('kind') == 'sg-io' and row.get('phase') == phase and row.get('cdb') == expected.hex(), 'Wrong command or ordering')
        require(row.get('accepted') is True and row.get('sense') == '', 'Failed SCSI command')
        for field in ('ioctl_rc', 'errno', 'status', 'masked_status', 'msg_status', 'host_status',
                      'driver_status', 'info', 'residual', 'sense_bytes'):
            require(integer(row.get(field), 0), 'Nonzero/invalid completion: ' + field)
        require(type(row.get('duration_ms')) is int and 0 <= row['duration_ms'] < 2**32, 'Invalid command duration')
    require(transaction.get('kind') == 'transaction' and transaction.get('partition') == 'boot_a' and
            integer(transaction.get('native_lba'), 153478) and integer(transaction.get('native_blocks'), 16) and
            integer(transaction.get('bytes'), 65536), 'Wrong transaction extent')
    for field in ('original_matches', 'write_attempted', 'pattern_written', 'pattern_flushed',
                  'pattern_matches', 'restore_written', 'restore_flushed', 'restore_matches'):
        require(integer(transaction.get(field), 1), 'Missing transaction proof: ' + field)
    require(integer(transaction.get('interrupted'), 0) and transaction.get('accepted') is True, 'Transaction failed or was interrupted')
    return dict(accepted=True, worker=worker, commands=rows[1:-1], transaction=transaction)


def observe(raw):
    text = raw.decode(errors='replace')
    banner = re.search(r'^Linux version ' + re.escape(RELEASE) + r'(?=\s|$)', text, re.M)
    if not banner:
        return None
    text = text[banner.start():]
    next_kernel = text.find('\nLinux version ')
    if next_kernel >= 0:
        text = text[:next_kernel + 1]
    if not text.endswith('\n'):
        return None
    lines = [line.removesuffix('\r') for line in text.split('\n')[:-1]]
    terminal_prefix = 'SHIBA_UFS_PREFIX_COMPLETE trial=' + TRIAL + ' '
    terminal = [i for i, line in enumerate(lines) if line.startswith(terminal_prefix)]
    if not terminal:
        return None
    require(len(terminal) == 1 and text.count('SHIBA_UFS_PREFIX_COMPLETE') == 1, 'Ambiguous terminal result')
    require(lines[terminal[0]] == terminal_prefix + 'accepted=true before=0 transaction=0 after=0', 'Local worker failed')
    markers = ['SHIBA_MAINLINE_INIT_REACHED trial=' + TRIAL + ' release=' + RELEASE,
               'SHIBA_UFS_PREFIX_STARTED trial=' + TRIAL,
               'SHIBA_UFS_PREFIX_WRITER_BEGIN trial=' + TRIAL,
               'SHIBA_UFS_PREFIX_WRITER_RETURN trial=' + TRIAL + ' rc=0']
    positions = []
    for marker in markers:
        stem = marker.split(' trial=', 1)[0]
        require(lines.count(marker) == 1 and text.count(stem) == 1, 'Missing/duplicate transaction marker')
        positions.append(lines.index(marker))
    require(positions == sorted(positions) and len(set(positions)) == 4 and positions[-1] < terminal[0], 'Invalid worker lifetime ordering')
    prefix = 'SHIBA_UFS_PREFIX_RECORD trial=' + TRIAL + ' '
    records = [(i, line[len(prefix):]) for i, line in enumerate(lines) if line.startswith(prefix)]
    require(text.count('SHIBA_UFS_PREFIX_RECORD') == len(records), 'Malformed or foreign producer record')
    require(text.count('SHIBA_UFS_PREFIX_HASH') == 2, 'Extra or missing full-hash producer')
    hashes = {}
    for phase in ('before', 'after'):
        expected = f'SHIBA_UFS_PREFIX_HASH phase={phase} partition=boot_a bytes=67108864 direct=1 ro=1 sha256={FULL_SHA256}'
        hits = [i for i, line in records if line == expected]
        require(len(hits) == 1, 'Missing or stale full hash: ' + phase)
        hashes[phase] = hits[0]
    commands = [(i, line) for i, line in records if line.startswith('{')]
    require(len(commands) == 8 and hashes['before'] < commands[0][0] and commands[-1][0] < hashes['after'] < terminal[0], 'Incomplete/misordered UART transaction')
    require(positions[-1] < hashes['before'], 'Receipts precede producer return')
    worker = dict(trial=TRIAL, before_exit=0, transaction_exit=0, after_exit=0, accepted=True)
    payload = json.dumps(worker) + '\n' + '\n'.join(line for _, line in commands) + '\n'
    return dict(trial=TRIAL, kernel_release=RELEASE, accepted=True, full_sha256=FULL_SHA256,
                direct_full_reads=2, receipt=parse_result(payload))


def collect(artifacts, ssh_command, still_same, deadline):
    # This function cannot start, cancel, retry or restore the local producer.
    from shiba_ufs_backup import run
    require(still_same(), 'Interface changed before result read')
    remaining = deadline - time.monotonic()
    require(remaining > 0, 'Observation deadline expired')
    response = run(ssh_command('cat /run/ufs-prefix/result.json /run/ufs-prefix/transaction.jsonl'),
                   timeout=min(6, remaining), text=True)
    # A preflight failure can publish result.json without transaction.jsonl.
    # Keep that partial stdout/stderr even when cat returns nonzero; this file
    # is diagnostic evidence only and never substitutes for accepted receipts.
    observation = dict(kind='unvalidated-ssh-read', trial=TRIAL, kernel_release=RELEASE,
                       exit_code=response.returncode, stdout=response.stdout[:32768],
                       stderr=response.stderr[:4096],
                       stdout_characters=len(response.stdout), stderr_characters=len(response.stderr),
                       stdout_sha256=hashlib.sha256(response.stdout.encode()).hexdigest(),
                       stderr_sha256=hashlib.sha256(response.stderr.encode()).hexdigest())
    fd = os.open(artifacts / 'ufs-prefix-read.private.json',
                 os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(observation, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    require(response.returncode == 0 and still_same() and time.monotonic() < deadline, 'Receipt read failed, identity changed or timed out')
    receipt = parse_result(response.stdout)
    until = min(deadline, time.monotonic() + 3)
    while True:
        raw = (artifacts / 'uart-screen.private.log').read_bytes()
        uart = observe(raw)
        require(time.monotonic() < deadline, 'UART observation exceeded deadline')
        if uart is not None:
            break
        require(time.monotonic() < until, 'Complete UART transaction receipt unavailable')
        time.sleep(.05)
    require(uart['receipt'] == receipt, 'UART and authenticated SSH receipts disagree')
    result = dict(accepted=True, trial=TRIAL, kernel_release=RELEASE, full_sha256=FULL_SHA256,
                  receipt=receipt, uart_sha256=hashlib.sha256(raw).hexdigest(),
                  ssh_receipt_sha256=hashlib.sha256(response.stdout.encode()).hexdigest(),
                  direct_full_reads=2, observer_remote_commands=1,
                  limits='Flush/readback and original full hash; no power-loss durability qualification')
    pending = artifacts / 'ufs-prefix-result.pending.json'
    final = artifacts / 'ufs-prefix-result.json'
    require(still_same() and time.monotonic() < deadline, 'Identity/deadline changed before receipt preparation')
    fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    require(still_same() and time.monotonic() < deadline, 'Identity/deadline changed before acceptance publication')
    os.link(pending, final)
    pending.unlink()
    return result
