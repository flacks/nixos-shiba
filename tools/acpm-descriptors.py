"""Decode bounded snapshot records, without dereferencing firmware addresses.

Field names assume the pinned vendor's 72-byte channel ABI. A valid frame proves
capture framing only: it does not prove ownership, coherence or usable queues.
"""
import re

PREFIX = 'shiba-acpm-snapshot:'
HEADER = re.compile(r'sample=([01]) uptime_ms=([0-9]{1,20}) table=([0-9a-f]{8}) count=([0-9]{1,2}) result=(-?[0-9]{1,10})')
ROW = re.compile(r'sample=([01]) descriptor=([0-9]{1,2}) word=(0|6|12) values=([0-9a-f]{8}(?:,[0-9a-f]{8}){5})')
COMPLETE = re.compile(r'complete samples=2 channels=([0-9]{1,2}),([0-9]{1,2}); no queue or indirect offsets followed')
FIELDS = ('id', 'flags', 'owner', 'type', 'fw_rx_rear', 'fw_rx_front',
          'fw_rx_base', 'indirect_location', 'indirect_base', 'indirect_size',
          'fw_tx_rear', 'fw_tx_front', 'fw_tx_base', 'qlen', 'mlen', 'credit',
          'mailbox_addr', 'ap_poll')


def assess_acpm(text):
    """Assess complete lines only; missing evidence stays pending until complete."""
    headers, rows, completion = {}, {}, None
    failure = None
    partial_record = PREFIX in text[text.rfind('\n') + 1:]
    complete_text = text[:text.rfind('\n') + 1]
    for line in complete_text.splitlines():
        if PREFIX not in line:
            continue
        record = line.split(PREFIX, 1)[1].rstrip('\r')
        if not record.startswith(' '):
            failure = 'malformed diagnostic prefix'
            break
        record = record[1:]
        if completion is not None:
            failure = 'record after completion'
            break
        if match := HEADER.fullmatch(record):
            sample, uptime, table, count, result = match.groups()
            sample, uptime, table, count, result = int(sample), int(uptime), int(table, 16), int(count), int(result)
            if sample != len(headers) or result != 0 or count > 16 or table % 4 or table > 0x58000 or count > (0x58000 - table) // 72:
                failure = 'invalid or duplicate header'
                break
            headers[sample] = {'uptime_ms': uptime, 'table': table, 'count': count}
        elif match := ROW.fullmatch(record):
            sample, descriptor, word, values = match.groups()
            key = (int(sample), int(descriptor), int(word))
            if key in rows or key[0] != len(headers) - 1 or key[1] >= headers[key[0]]['count']:
                failure = 'invalid or duplicate descriptor chunk'
                break
            rows[key] = [int(v, 16) for v in values.split(',')]
        elif match := COMPLETE.fullmatch(record):
            if completion is not None:
                failure = 'duplicate completion'
                break
            completion = tuple(map(int, match.groups()))
        else:
            failure = 'diagnostic error or malformed record'
            break
    result = {'acpm_valid': False, 'acpm_failure': failure is not None,
              'failure_reason': failure, 'complete_seen': completion is not None,
              'partial_record': partial_record,
              'header_count': len(headers), 'descriptor_chunk_count': len(rows)}
    if failure or completion is None or partial_record:
        return result
    if set(headers) != {0, 1} or tuple(headers[i]['count'] for i in (0, 1)) != completion:
        failure = 'completion/header mismatch'
    elif headers[1]['uptime_ms'] - headers[0]['uptime_ms'] < 100:
        failure = 'observation interval shorter than 100ms'
    else:
        expected = {(s, d, w) for s in (0, 1) for d in range(headers[s]['count']) for w in (0, 6, 12)}
        if set(rows) != expected:
            failure = 'missing or extra descriptor chunks'
    if failure:
        result.update(acpm_failure=True, failure_reason=failure)
        return result
    samples = []
    for sample in (0, 1):
        descriptors = []
        for descriptor in range(headers[sample]['count']):
            words = sum((rows[sample, descriptor, w] for w in (0, 6, 12)), [])
            decoded = dict(zip(FIELDS, words))
            decoded['owner'] -= (1 << 32) if decoded['owner'] & (1 << 31) else 0
            decoded.update(index=descriptor, words=words, field=words[1] & 0x3fffffff,
                           late_init=bool(words[1] & (1 << 30)), use_sacpm=bool(words[1] & (1 << 31)))
            descriptors.append(decoded)
        samples.append({**headers[sample], 'descriptors': descriptors})
    result.update(acpm_valid=True, samples=samples,
                  tables_equal=all(samples[0][k] == samples[1][k] for k in ('table', 'count', 'descriptors')),
                  abi='Pinned vendor 72-byte layout; interpretation unqualified on hardware',
                  limits='No queue/indirect offsets followed; framing is not ownership or coherence proof')
    return result
