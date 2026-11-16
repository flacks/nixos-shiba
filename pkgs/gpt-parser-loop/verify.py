"""Inspect native helper bytes and execute only its pre-I/O argument refusal."""
from pathlib import Path
import hashlib
import json
import platform
import struct
import subprocess
import sys


def main(output):
    assert platform.machine() == 'aarch64', 'Native ARM execution required'
    binary = output / 'bin/shiba-gpt-parser-loop'
    raw = binary.read_bytes()
    assert raw[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<H', raw, 18)[0] == 183
    result = subprocess.run([str(binary), 'forbidden-argument'], stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=10, close_fds=True)
    assert result.returncode == 1 and not result.stderr, result
    refusal = json.loads(result.stdout)
    assert refusal['kind'] == 'shiba-gpt-parser-loop' and refusal['status'] == 'refused'
    for field in ('cases_started', 'cases_passed', 'loops_configured', 'loops_retired',
                  'logical_bytes', 'pwrite_bytes', 'media_writes'):
        assert refusal[field] == 0, (field, refusal)
    assert refusal['cases'] == [] and refusal['retirement'] == 'verified'
    manifest = json.loads((output / 'share/shiba-gpt-parser-loop/cases-manifest.json').read_bytes())
    assert len(manifest['cases']) == 6 and manifest['logical_bytes_total'] == 6291456
    assert manifest['sparse_pwrite_bytes_total'] == 248832
    print(json.dumps({'system': 'aarch64-linux', 'binary_sha256': hashlib.sha256(raw).hexdigest(),
                      'entry_refusal': refusal, 'native_entry_refusal_accepted': True,
                      'scope': 'Native ELF and argument refusal only; no positive helper, loop, mount or hardware execution'}))


if __name__ == '__main__':
    assert len(sys.argv) == 2
    main(Path(sys.argv[1]))
