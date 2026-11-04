"""Fingerprint previously validated Shiba GPT structures; never open a device.

This encoding is not a GPT validator. Its producer must validate and review the
pair before using its digest as the physical-root boot policy.
"""

import hashlib

DOMAIN = b'shiba-physical-root-layout-v1\0'


def canonical_metadata(primary, backup):
    if type(primary) is not bytes or type(backup) is not bytes:
        raise ValueError('Immutable native GPT snapshot bytes are required')
    if len(primary) != 24576 or len(backup) != 20480:
        raise ValueError('Unexpected native GPT snapshot lengths')
    return (DOMAIN + primary[:512] + primary[4096:4188] + primary[8192:]
            + backup[:16384] + backup[16384:16476])


def layout_fingerprint(primary, backup):
    return hashlib.sha256(canonical_metadata(primary, backup)).hexdigest()
