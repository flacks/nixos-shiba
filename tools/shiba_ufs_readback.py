"""Parse the fixed direct-read observation; no I/O or original-match assertion."""
from shiba_ufs_filesystem_host import ORIGINAL_BYTES, _record, _require, _sha, _integer


def parse_readback(raw, *, receiver_unused):
    _require(type(receiver_unused) is bool, 'Invalid expected readback mode')
    value = _record(raw)
    _require(set(value) == {'original_sha256','bytes','read_only','receiver_unused'}, 'Readback schema changed')
    _require(_sha(value['original_sha256']) and value['read_only'] is True and
             value['receiver_unused'] is receiver_unused, 'Readback identity/mode changed')
    _integer(value['bytes'],ORIGINAL_BYTES,ORIGINAL_BYTES)
    return value
