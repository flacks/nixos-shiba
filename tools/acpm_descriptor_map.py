#!/usr/bin/env python3
"""Map saved descriptors to reference-only consumers; never authorize MMIO or RX."""
import argparse
import json
from pathlib import Path


def describe(snapshot, reference):
    for callback in reference['callback_associations']:
        if type(callback['payload_ignored']) is not bool:
            raise ValueError('payload_ignored must be a boolean source annotation')
        if not any((callback['path'], callback['channel_id']) == (c['path'], c['channel_id'])
                   for c in reference['clients']):
            raise ValueError('callback has no matching reference DT client')
    rows = snapshot['descriptor_words']
    if not isinstance(rows, list) or len(rows) != 16:
        raise ValueError('expected 16 saved descriptor rows')
    channels = []
    for index, d in enumerate(rows):
        if not isinstance(d, list) or len(d) != 18 or any(
                type(word) is not int or not 0 <= word < 1 << 32 for word in d):
            raise ValueError('expected 18 unsigned 32-bit words per row')
        ident, field, owner, kind = d[:4]
        if ident != index:
            raise ValueError('descriptor ID must match its snapshot index')
        if field & 0x3fffffff != 1 << ident or kind not in (1, 2) or d[17] not in (0, 1):
            raise ValueError('unsupported descriptor field, type or polling flag')
        candidates = [c for c in reference['callback_associations'] if c['channel_id'] == ident]
        notification = (kind == 2 and not d[17] and d[13] == 1 and d[14] == 0 and
                        not field & 0xc0000000 and candidates and
                        all(c['payload_ignored'] for c in candidates))
        payload = ('notification-only-reference' if notification else
                   'zero-length-unresolved' if kind == 2 and not d[14] else
                   'subword-buffer-unresolved' if kind == 2 and d[14] % 4 else
                   'buffer-unqualified' if kind == 2 else 'queue-unqualified')
        channels.append({'id': ident, 'type': 'buffer' if kind == 2 else 'queue',
                         'polling': bool(d[17]), 'owner_mask': owner,
                         'late_init': bool(field & (1 << 30)),
                         'sacpm': bool(field & (1 << 31)),
                         'raw_qlen': d[13], 'raw_mlen': d[14],
                         'raw_rx_base': d[12], 'payload_kind': payload,
                         'reference_callbacks': candidates,
                         'reference_clients': [c for c in reference['clients'] if c['channel_id'] == ident],
                         'mmio_access_allowed': False})
    nonpoll = [c['id'] for c in channels if not c['polling']]
    known = [c['id'] for c in channels if c['payload_kind'] == 'notification-only-reference']
    return {'scope': 'saved snapshot plus reference associations; no live ownership',
            'activation_ready': False, 'live_ownership_established': False,
            'reference_scope': reference['source_scope'],
            'channels': channels, 'nonpoll_ids': nonpoll,
            'reference_notification_ids': known,
            'unresolved_nonpoll_ids': [i for i in nonpoll if i not in known]}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('reference', type=Path)
    args = parser.parse_args()
    try:
        result = describe(json.loads(args.snapshot.read_text()),
                          json.loads(args.reference.read_text()))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
